// type2rib collects a read-only EVPN Type-2 snapshot from a local GoBGP socket.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/osrg/gobgp/v4/api"
	"github.com/romanspb80/evpn-for-ovn/pkg/evpn"
	"golang.org/x/sys/unix"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
)

func processStartTicks(pid int) (string, error) {
	data, err := os.ReadFile(fmt.Sprintf("/proc/%d/stat", pid))
	if err != nil {
		return "", err
	}
	end := strings.LastIndexByte(string(data), ')')
	if end < 0 {
		return "", fmt.Errorf("invalid process stat")
	}
	fields := strings.Fields(string(data[end+1:]))
	if len(fields) < 20 {
		return "", fmt.Errorf("incomplete process stat")
	}
	return fields[19], nil
}

// sessionSnapshot projects only non-secret fields from the actual ListPeer
// response. In particular a disabled family is explicitly false, never omitted.
func sessionSnapshot(ctx context.Context, client api.GoBgpServiceClient, address string) (any, error) {
	stream, err := client.ListPeer(ctx, &api.ListPeerRequest{Address: address})
	if err != nil {
		return nil, err
	}
	var peers []map[string]any
	for {
		response, err := stream.Recv()
		if err == io.EOF {
			break
		}
		if err != nil {
			return nil, err
		}
		peer := response.GetPeer()
		if peer == nil || peer.GetConf() == nil || peer.GetState() == nil {
			return nil, fmt.Errorf("incomplete peer response")
		}
		conf, state := peer.GetConf(), peer.GetState()
		if conf.GetNeighborAddress() != address || state.GetNeighborAddress() != address {
			return nil, fmt.Errorf("unexpected peer address")
		}
		families := []map[string]any{}
		for _, family := range peer.GetAfiSafis() {
			if family == nil || family.GetState() == nil || family.GetState().GetFamily() == nil {
				return nil, fmt.Errorf("incomplete peer family state")
			}
			f := family.GetState().GetFamily()
			families = append(families, map[string]any{"state": map[string]any{"family": map[string]any{"afi": f.GetAfi(), "safi": f.GetSafi()}, "enabled": family.GetState().GetEnabled()}})
		}
		peers = append(peers, map[string]any{"conf": map[string]any{"neighbor_address": conf.GetNeighborAddress(), "peer_asn": conf.GetPeerAsn()}, "state": map[string]any{"neighbor_address": state.GetNeighborAddress(), "peer_asn": state.GetPeerAsn(), "session_state": state.GetSessionState()}, "afi_safis": families})
		if len(peers) > 1 {
			return nil, fmt.Errorf("ambiguous peer response")
		}
	}
	if len(peers) != 1 {
		return nil, fmt.Errorf("missing peer response")
	}
	return peers, nil
}

func checkPeerFD(fd int) error {
	if fd < 0 {
		return fmt.Errorf("missing authenticated peer pidfd")
	}
	fds := []unix.PollFd{{Fd: int32(fd), Events: unix.POLLIN}}
	n, err := unix.Poll(fds, 0)
	if err != nil || n != 0 || fds[0].Revents != 0 {
		return fmt.Errorf("speaker pidfd is not live: %v", err)
	}
	return nil
}

func run() error {
	socket := flag.String("socket", "", "GoBGP Unix socket")
	routerID := flag.String("router-id", "", "expected speaker router ID")
	pid := flag.Int("pid", 0, "attested speaker PID")
	ticks := flag.String("start-ticks", "", "attested speaker process start ticks")
	peerAddress := flag.String("peer", "", "read-only ListPeer instead of Type-2 snapshot")
	flag.Parse()
	if *peerAddress != "" {
		ip := net.ParseIP(*peerAddress)
		if ip == nil || ip.To4() == nil || ip.String() != *peerAddress {
			return fmt.Errorf("invalid peer address")
		}
	}
	if *socket == "" || *routerID == "" || *pid <= 0 || *ticks == "" {
		return fmt.Errorf("socket, router-id, pid and start-ticks are required")
	}
	checkProcess := func() error {
		actual, err := processStartTicks(*pid)
		if err != nil {
			return err
		}
		if actual != *ticks {
			return fmt.Errorf("speaker PID %s start ticks changed", strconv.Itoa(*pid))
		}
		return nil
	}
	if err := checkProcess(); err != nil {
		return err
	}
	// A successful dial pins the actual socket peer until after the final RPC.
	// Do not silently reconnect to a replacement speaker during the observation.
	var pinMu sync.Mutex
	pin := -1
	closed := false
	defer func() {
		pinMu.Lock()
		defer pinMu.Unlock()
		closed = true
		if pin >= 0 {
			_ = unix.Close(pin)
		}
	}()
	conn, err := grpc.NewClient("unix://"+*socket, grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) {
			raw, err := (&net.Dialer{}).DialContext(ctx, "unix", *socket)
			if err != nil {
				return nil, err
			}
			unixConn, ok := raw.(*net.UnixConn)
			if !ok {
				raw.Close()
				return nil, fmt.Errorf("speaker socket is not Unix")
			}
			sc, err := unixConn.SyscallConn()
			if err != nil {
				raw.Close()
				return nil, err
			}
			var peer *unix.Ucred
			var peerErr error
			peerFD := -1
			err = sc.Control(func(fd uintptr) {
				peer, peerErr = unix.GetsockoptUcred(int(fd), unix.SOL_SOCKET, unix.SO_PEERCRED)
				if peerErr == nil && peer != nil && int(peer.Pid) == *pid && peer.Uid == 0 {
					peerFD, peerErr = unix.GetsockoptInt(int(fd), unix.SOL_SOCKET, unix.SO_PEERPIDFD)
				}
			})
			if err != nil || peerErr != nil || peer == nil || int(peer.Pid) != *pid || peer.Uid != 0 || peerFD < 0 {
				if peerFD >= 0 {
					_ = unix.Close(peerFD)
				}
				raw.Close()
				return nil, fmt.Errorf("socket peer credentials/pidfd do not match attested speaker")
			}
			if err := checkProcess(); err != nil {
				_ = unix.Close(peerFD)
				raw.Close()
				return nil, err
			}
			if err := checkPeerFD(peerFD); err != nil {
				_ = unix.Close(peerFD)
				raw.Close()
				return nil, err
			}
			pinMu.Lock()
			if closed || pin >= 0 {
				pinMu.Unlock()
				_ = unix.Close(peerFD)
				raw.Close()
				return nil, fmt.Errorf("speaker reconnect is not allowed")
			}
			pin = peerFD
			pinMu.Unlock()
			return raw, nil
		}))
	if err != nil {
		return err
	}
	defer conn.Close()
	client := api.NewGoBgpServiceClient(conn)
	gate := evpn.GoBGPIdentityReadiness{Client: client, ASN: 64512, RouterID: *routerID}
	adapter := evpn.GoBGPType2Adapter{Client: client, Gate: gate}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	var observation any
	if *peerAddress != "" {
		if err = gate.Check(ctx); err != nil {
			return err
		}
		observation, err = sessionSnapshot(ctx, client, *peerAddress)
	} else {
		observation, err = adapter.Snapshot(ctx)
	}
	if err != nil {
		return err
	}
	if err := checkProcess(); err != nil {
		return err
	}
	pinMu.Lock()
	err = checkPeerFD(pin)
	pinMu.Unlock()
	if err != nil {
		return err
	}
	return json.NewEncoder(os.Stdout).Encode(observation)
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
