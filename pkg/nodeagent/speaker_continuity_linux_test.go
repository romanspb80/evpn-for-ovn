package nodeagent

import (
	"bufio"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"golang.org/x/sys/unix"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

type speakerReadinessError struct{ err error }

func (g speakerReadinessError) Check(context.Context) error { return g.err }

func TestSpeakerRPCUnavailable(t *testing.T) {
	stopped := status.Error(codes.Unknown, "server stopped")
	for _, failure := range []error{stopped, fmt.Errorf("speaker GetBgp: %w", stopped),
		status.Error(codes.Unavailable, "socket unavailable"), status.Error(codes.DeadlineExceeded, "paused")} {
		if !speakerRPCUnavailable(failure) {
			t.Fatalf("known RPC availability status lost: %v", failure)
		}
	}
	for _, failure := range []error{
		status.Error(codes.Unknown, "server stopped unexpectedly"),
		status.Error(codes.Unknown, "identity differs"),
		status.Error(codes.PermissionDenied, "server stopped"),
		errors.New("server stopped"),
		errors.Join(stopped, errors.New("independent identity failure")),
		fmt.Errorf("wrapped: %w", errors.Join(stopped, errors.New("identity differs"))),
	} {
		if speakerRPCUnavailable(failure) {
			t.Fatalf("unproven or mixed RPC failure classified as availability: %v", failure)
		}
	}
}

func TestAttestedReadinessCancellation(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	rpcCanceled := fmt.Errorf("speaker GetBgp: %w", status.Error(codes.Canceled, "caller canceled"))
	gate := attestedReadiness{readiness: speakerReadinessError{rpcCanceled}}
	if !inventoryObservationCanceled(gate.Check(ctx)) {
		t.Fatal("gRPC caller cancellation became a trust incident")
	}
	if inventoryObservationCanceled(gate.Check(context.Background())) {
		t.Fatal("remote cancellation without caller cancellation was trusted")
	}
	identityFailure := errors.New("speaker identity differs")
	gate.readiness = speakerReadinessError{identityFailure}
	if err := gate.Check(ctx); err != identityFailure {
		t.Fatal("caller cancellation masked a real identity failure")
	}
}

func TestAttestedReadinessUnboundTransportFailure(t *testing.T) {
	temporary := &inventoryFailure{Cause: "speaker-transport-unavailable", Err: unix.ENOENT}
	guard := &unixSpeakerContinuity{dialFailure: temporary}
	gate := attestedReadiness{readiness: speakerReadinessError{status.Error(codes.Unavailable, "dial failed")}, continuity: guard}
	if cause, security := inventoryFailureClass(gate.Check(context.Background())); cause != temporary.Cause || security {
		t.Fatal("actual unbound transport failure was not preserved")
	}
	gate.readiness = speakerReadinessError{errors.New("speaker ASN differs")}
	if _, security := inventoryFailureClass(gate.Check(context.Background())); !security {
		t.Fatal("stale dial failure masked an observed speaker identity mismatch")
	}
	gate.readiness = speakerReadinessError{status.Error(codes.Unknown, "server stopped")}
	for _, dialFailure := range []error{nil, temporary} {
		guard.dialFailure = dialFailure
		if _, security := inventoryFailureClass(gate.Check(context.Background())); !security {
			t.Fatal("shutdown message without attested peer evidence was trusted")
		}
	}
}

func TestSpeakerPIDFDPollInterrupted(t *testing.T) {
	for _, tc := range []struct {
		name    string
		revents int16
		err     error
	}{
		{name: "alive"},
		{name: "exited", revents: unix.POLLIN},
		{name: "invalid", err: unix.EBADF},
	} {
		t.Run(tc.name, func(t *testing.T) {
			calls := 0
			fds := []unix.PollFd{{Fd: 42, Events: unix.POLLIN}}
			err := pollSpeakerPIDFD(fds, func(got []unix.PollFd, timeout int) (int, error) {
				calls++
				if len(got) != 1 || got[0].Fd != 42 || got[0].Events != unix.POLLIN || timeout != 0 {
					t.Fatal("pidfd or nonblocking check changed")
				}
				if calls <= 2 {
					return -1, unix.EINTR
				}
				if calls > 3 {
					t.Fatal("retried a completed check")
				}
				got[0].Revents = tc.revents
				return 0, tc.err
			})
			if err != tc.err || fds[0].Revents != tc.revents || calls != 3 {
				t.Fatalf("poll outcome lost: err=%v revents=%d calls=%d", err, fds[0].Revents, calls)
			}
		})
	}
}

func TestSpeakerPeerHelper(t *testing.T) {
	path := os.Getenv("EVPN_PEER_HELPER_SOCKET")
	if path == "" {
		return
	}
	l, err := net.Listen("unix", path)
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	fmt.Println("peer-listening")
	for {
		c, err := l.Accept()
		if err != nil {
			return
		}
		c.Close()
	}
}

func TestSpeakerProcessContinuity(t *testing.T) {
	if _, err := os.Readlink("/proc/1/ns/pid"); err != nil {
		t.Skip("requires root visibility of host PID namespace; run the race test binary as root")
	}
	path := filepath.Join(t.TempDir(), "peer.sock")
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}

	start := func() *exec.Cmd {
		t.Helper()
		cmd := exec.Command(exe, "-test.run=^TestSpeakerPeerHelper$")
		cmd.Env = append(os.Environ(), "EVPN_PEER_HELPER_SOCKET="+path)
		out, err := cmd.StdoutPipe()
		if err != nil {
			t.Fatal(err)
		}
		cmd.Stderr = os.Stderr
		if err := cmd.Start(); err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() {
			if cmd.ProcessState == nil {
				cmd.Process.Kill()
				cmd.Wait()
			}
		})
		ready := make(chan bool, 1)
		go func() {
			s := bufio.NewScanner(out)
			for s.Scan() {
				if s.Text() == "peer-listening" {
					ready <- true
					return
				}
			}
			ready <- false
		}()
		select {
		case ok := <-ready:
			if !ok {
				t.Fatal("helper did not listen")
			}
		case <-time.After(5 * time.Second):
			t.Fatal("helper startup timeout")
		}
		return cmd
	}
	child := start()
	process, err := readSpeakerProcess(int32(child.Process.Pid), uint32(os.Geteuid()))
	if err != nil {
		t.Fatal(err)
	}
	a, source, _ := providerFixture(int32(child.Process.Pid), uint32(os.Geteuid()), process.ExecutableSHA256)
	source.runtime.PIDNamespace = process.PIDNamespace
	rejectedAttestor := *a
	rejectedAttestor.config.ExecutableSHA256 = strings.Repeat("f", 64)
	rejected := &unixSpeakerContinuity{attestor: &rejectedAttestor}
	if c, err := rejected.DialContext(context.Background(), "unix://"+path); err == nil {
		c.Close()
		t.Fatal("wrong peer executable accepted")
	}
	if err := rejected.Check(context.Background()); err == nil {
		t.Fatal("failed binding must not establish continuity")
	}
	guard := &unixSpeakerContinuity{attestor: a}
	defer guard.Close()
	if err := guard.Check(context.Background()); err == nil {
		t.Fatal("unbound guard accepted")
	}
	for i := 0; i < 2; i++ {
		c, err := guard.DialContext(context.Background(), "unix://"+path)
		if err != nil {
			t.Fatal(err)
		}
		c.Close()
		if err := guard.Check(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	ev := guard.Evidence()
	first, err := guard.Incarnation()
	if err != nil {
		t.Fatal(err)
	}
	again, err := guard.Incarnation()
	if err != nil || first != again {
		t.Fatal("incarnation not stable")
	}
	rpcFailure := status.Error(codes.DeadlineExceeded, "paused speaker")
	readiness := attestedReadiness{readiness: speakerReadinessError{rpcFailure}, continuity: guard}
	for _, failure := range []error{rpcFailure, fmt.Errorf("speaker GetBgp: %w",
		status.Error(codes.Unknown, "server stopped"))} {
		readiness.readiness = speakerReadinessError{failure}
		if cause, security := inventoryFailureClass(readiness.Check(context.Background())); cause != "attested-speaker-rpc-unavailable" || security {
			t.Fatal("freshly attested same-peer RPC outage was not availability")
		}
	}
	source.err = fmt.Errorf("API unavailable")
	guard.dialFailure = &inventoryFailure{Cause: "speaker-transport-unavailable", Err: unix.ECONNREFUSED}
	if _, security := inventoryFailureClass(readiness.Check(context.Background())); !security {
		t.Fatal("RPC outage masked independent attestation failure")
	}
	if cached, err := guard.Incarnation(); err != nil || cached != first {
		t.Fatal("incarnation accessor performed full attestation")
	}
	if err := guard.Check(context.Background()); err == nil {
		t.Fatal("Check ignored unavailable API")
	}
	missingProcess := &os.PathError{Op: "readlink", Path: fmt.Sprintf("/proc/%d/ns/pid", child.Process.Pid), Err: os.ErrNotExist}
	// I2/I4: disappearing proc evidence alone is not availability proof.
	if got := speakerProcessFailure(missingProcess, int32(child.Process.Pid), guard.fd); got != missingProcess {
		t.Fatal("live peer proc failure was downgraded")
	}
	source.err = nil
	if ev.PID != int32(child.Process.Pid) || ev.BootID == "" || ev.StartTicks == "" {
		t.Fatalf("bad evidence: %+v", ev)
	}
	exited := make(chan error, 1)
	go func() {
		time.Sleep(10 * time.Millisecond)
		exited <- child.Process.Kill()
	}()
	if cause, security := inventoryFailureClass(speakerProcessFailure(missingProcess,
		int32(child.Process.Pid), guard.fd)); cause != "verified-speaker-exit" || security {
		t.Fatal("proc teardown preceding pidfd readiness lost verified exit")
	}
	if err := <-exited; err != nil {
		t.Fatal(err)
	}
	child.Wait()
	readiness.readiness = speakerReadinessError{status.Error(codes.Unknown, "server stopped")}
	if cause, security := inventoryFailureClass(readiness.Check(context.Background())); cause != "verified-speaker-exit" || security {
		t.Fatal("shutdown RPC lost independently verified peer exit")
	}
	if cause, security := inventoryFailureClass(guard.Check(context.Background())); cause != "verified-speaker-exit" || security {
		t.Fatal("pidfd-confirmed exit was not classified as temporary")
	}
	if cause, security := inventoryFailureClass(speakerProcessFailure(fmt.Errorf("attestation: %w", missingProcess),
		int32(child.Process.Pid), guard.fd)); cause != "verified-speaker-exit" || security {
		t.Fatal("proc disappearance race lost verified process-exit classification")
	}
	// I2/I4: death cannot mask an independently observed integrity failure.
	for _, failure := range []error{
		&os.PathError{Op: "open", Path: "/etc/evpn/provider.json", Err: os.ErrNotExist},
		&os.PathError{Op: "open", Path: fmt.Sprintf("/proc/%d/ns/pid", child.Process.Pid+1), Err: os.ErrNotExist},
		&os.PathError{Op: "open", Path: missingProcess.Path, Err: os.ErrPermission},
		errors.New("speaker workload identity changed"),
		os.ErrNotExist,
	} {
		if got := speakerProcessFailure(failure, int32(child.Process.Pid), guard.fd); got != failure {
			t.Fatalf("unrelated integrity error downgraded after peer exit: %v", failure)
		}
	}
	for _, fd := range []int{0x7fffffff, -1} {
		if got := speakerProcessFailure(missingProcess, int32(child.Process.Pid), fd); got != missingProcess {
			t.Fatal("invalid pidfd supplied availability proof")
		}
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	replacement := start()
	if c, err := guard.DialContext(context.Background(), "unix://"+path); err == nil {
		c.Close()
		t.Fatal("replacement peer accepted")
	}
	source.runtime.PIDs = []int32{int32(replacement.Process.Pid)}
	newGuard := &unixSpeakerContinuity{attestor: a}
	defer newGuard.Close()
	c, err := newGuard.DialContext(context.Background(), "unix://"+path)
	if err != nil {
		t.Fatal(err)
	}
	c.Close()
	next, err := newGuard.Incarnation()
	if err != nil || next == first {
		t.Fatal("new speaker process incarnation not distinguished")
	}
	if err := guard.Close(); err != nil {
		t.Fatal(err)
	}
	if c, err := guard.DialContext(context.Background(), "unix://"+path); err == nil {
		c.Close()
		t.Fatal("closed guard rebound")
	}
}

func TestSpeakerExecutablePinReuseConditions(t *testing.T) {
	old := time.Now().Add(-time.Hour)
	stat := func() unix.Stat_t {
		var st unix.Stat_t
		st.Dev, st.Ino, st.Size = 7, 11, 4096
		st.Mtim = unix.NsecToTimespec(old.UnixNano())
		st.Ctim = unix.NsecToTimespec(old.UnixNano())
		return st
	}
	base := stat()
	same := stat()
	pin := newSpeakerExecutablePin("digest", &base, &same, time.Now())
	if !pin.cacheable || !pin.matches(&same) {
		t.Fatal("settled unchanged executable was not reusable")
	}
	for name, mutate := range map[string]func(*unix.Stat_t){
		"inode":  func(st *unix.Stat_t) { st.Ino++ },
		"device": func(st *unix.Stat_t) { st.Dev++ },
		"size":   func(st *unix.Stat_t) { st.Size++ },
		"mtime":  func(st *unix.Stat_t) { st.Mtim.Nsec++ },
		"ctime":  func(st *unix.Stat_t) { st.Ctim.Sec++ },
	} {
		changed := stat()
		mutate(&changed)
		if pin.matches(&changed) {
			t.Fatalf("pinned digest reused after %s changed", name)
		}
		if p := newSpeakerExecutablePin("digest", &base, &changed, time.Now()); p.cacheable {
			t.Fatalf("file changing during hashing (%s) was cacheable", name)
		}
	}
	fresh := stat()
	fresh.Ctim = unix.NsecToTimespec(time.Now().UnixNano())
	if newSpeakerExecutablePin("digest", &fresh, &fresh, time.Now()).cacheable {
		t.Fatal("racy recently changed executable was cacheable")
	}
	future := stat()
	future.Mtim = unix.NsecToTimespec(time.Now().Add(time.Hour).UnixNano())
	if newSpeakerExecutablePin("digest", &future, &future, time.Now()).cacheable {
		t.Fatal("executable with future timestamp was cacheable")
	}
	var zero speakerExecutablePin
	var nilPin *speakerExecutablePin
	if zero.matches(&base) || nilPin.matches(&base) {
		t.Fatal("unset pin reused a digest")
	}
}

func TestSpeakerExecHelper(t *testing.T) {
	if os.Getenv("EVPN_EXEC_HELPER") == "" {
		return
	}
	fmt.Println("exec-helper-ready")
	input := bufio.NewScanner(os.Stdin)
	for input.Scan() {
		if input.Text() == "exec" {
			if err := unix.Exec(os.Args[0], os.Args, os.Environ()); err != nil {
				t.Fatal(err)
			}
		}
	}
}

func copySpeakerTestExecutable(t *testing.T, from, to string, extra []byte) {
	t.Helper()
	in, err := os.Open(from)
	if err != nil {
		t.Fatal(err)
	}
	defer in.Close()
	out, err := os.OpenFile(to, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o755)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := io.Copy(out, in); err == nil {
		_, err = out.Write(extra)
	}
	if err != nil {
		out.Close()
		t.Fatal(err)
	}
	if err := out.Close(); err != nil {
		t.Fatal(err)
	}
}

type acceptingSpeakerAttestor struct{}

func (acceptingSpeakerAttestor) attest(context.Context, SpeakerProcessEvidence) (speakerAttestationEvidence, error) {
	return speakerAttestationEvidence{}, nil
}

// The continuity digest reuse must never mask a same-PID exec of different
// bytes at the same path, the case a pinned digest alone cannot distinguish.
func TestSpeakerContinuityDigestReuseDetectsExecTransition(t *testing.T) {
	if _, err := os.Readlink("/proc/1/ns/pid"); err != nil {
		t.Skip("requires root visibility of host PID namespace; run the race test binary as root")
	}
	oldSettle := speakerExecutableSettle
	speakerExecutableSettle = 0
	t.Cleanup(func() { speakerExecutableSettle = oldSettle })
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	helper := filepath.Join(dir, "speaker")
	copySpeakerTestExecutable(t, self, helper, nil)
	time.Sleep(20 * time.Millisecond)
	cmd := exec.Command(helper, "-test.run=^TestSpeakerExecHelper$")
	cmd.Env = append(os.Environ(), "EVPN_EXEC_HELPER=1")
	stdin, err := cmd.StdinPipe()
	if err != nil {
		t.Fatal(err)
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { cmd.Process.Kill(); cmd.Wait() })
	lines := bufio.NewScanner(stdout)
	waitReady := func() {
		t.Helper()
		done := make(chan bool, 1)
		go func() {
			for lines.Scan() {
				if lines.Text() == "exec-helper-ready" {
					done <- true
					return
				}
			}
			done <- false
		}()
		select {
		case ok := <-done:
			if !ok {
				t.Fatal("exec helper did not become ready")
			}
		case <-time.After(10 * time.Second):
			t.Fatal("exec helper startup timeout")
		}
	}
	waitReady()
	pid, uid := int32(cmd.Process.Pid), uint32(os.Geteuid())
	process, pin, err := readSpeakerProcessWithPin(pid, uid, nil)
	if err != nil {
		t.Fatal(err)
	}
	if !pin.cacheable {
		t.Fatal("test executable must be eligible for digest reuse")
	}
	reused, reusedPin, err := readSpeakerProcessWithPin(pid, uid, &pin)
	if err != nil || reused != process || reusedPin != pin {
		t.Fatalf("unchanged executable was not reused: %v", err)
	}
	pidfd, err := unix.PidfdOpen(int(pid), 0)
	if err != nil {
		t.Skipf("pidfd_open unavailable: %v", err)
	}
	guard := &unixSpeakerContinuity{attestor: acceptingSpeakerAttestor{}, fd: pidfd, bound: true, evidence: process, executable: pin}
	defer guard.Close()
	if err := guard.Check(context.Background()); err != nil {
		t.Fatalf("unchanged speaker rejected: %v", err)
	}
	// Replace the executable path with different bytes, then exec the same PID.
	replacement := filepath.Join(dir, "speaker.next")
	copySpeakerTestExecutable(t, self, replacement, []byte("replacement"))
	if err := os.Rename(replacement, helper); err != nil {
		t.Fatal(err)
	}
	if _, err := io.WriteString(stdin, "exec\n"); err != nil {
		t.Fatal(err)
	}
	waitReady()
	exe, err := os.Readlink(fmt.Sprintf("/proc/%d/exe", pid))
	if err != nil || exe != process.Executable {
		t.Fatalf("exec changed the executable path (%q, %v); test premise requires the same path", exe, err)
	}
	if err := guard.Check(context.Background()); err == nil {
		t.Fatal("same-PID exec of different bytes at the same path was accepted")
	}
	changed, _, err := readSpeakerProcessWithPin(pid, uid, &pin)
	if err != nil {
		t.Fatal(err)
	}
	want := sha256.New()
	file, err := os.Open(fmt.Sprintf("/proc/%d/exe", pid))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := io.Copy(want, file); err != nil {
		t.Fatal(err)
	}
	file.Close()
	if changed.ExecutableSHA256 != hex.EncodeToString(want.Sum(nil)) || changed.ExecutableSHA256 == process.ExecutableSHA256 {
		t.Fatal("pinned digest was reused for a different running executable image")
	}
}
