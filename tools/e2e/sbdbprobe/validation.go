package main

import (
	"fmt"
	"net/netip"
	"regexp"
)

const serviceDNS = "secondary-ovn.cni-test.svc"
const servicePort = 6642

var chassisName = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]*$`)
var chassisUUID = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)

type chassis struct {
	UUID string `ovsdb:"_uuid" json:"uuid"`
	Name string `ovsdb:"name" json:"name"`
}

func checkArgs(vip, name, id string) error {
	ip, err := netip.ParseAddr(vip)
	if err != nil || !ip.Is4() || ip.IsUnspecified() || ip.String() != vip {
		return fmt.Errorf("invalid expected Service IPv4")
	}
	if !chassisName.MatchString(name) || !chassisUUID.MatchString(id) || id == "00000000-0000-0000-0000-000000000000" {
		return fmt.Errorf("invalid expected Chassis identity")
	}
	return nil
}

func checkDNS(addresses []string, vip string) error {
	if len(addresses) != 1 || addresses[0] != vip {
		return fmt.Errorf("DNS addresses %v do not equal expected Service IPv4 %s", addresses, vip)
	}
	return nil
}

func checkRows(rows []*chassis, name, id string) error {
	if len(rows) != 1 || rows[0] == nil || rows[0].Name != name || rows[0].UUID != id {
		return fmt.Errorf("expected exactly one matching Chassis name and UUID")
	}
	return nil
}
