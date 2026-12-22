package main

import "testing"

const testID = "d208364f-07ed-4571-a7bf-eeb166bde498"

func TestArgs(t *testing.T) {
	for _, v := range []struct {
		label, vip, name, id string
		ok                   bool
	}{
		{"valid", "10.96.5.4", "worker-1", testID, true},
		{"IPv6", "::1", "worker-1", testID, false},
		{"invalid IP", "10.96.999.4", "worker-1", testID, false},
		{"unspecified", "0.0.0.0", "worker-1", testID, false},
		{"invalid name", "10.96.5.4", "bad name", testID, false},
		{"nil UUID", "10.96.5.4", "worker-1", "00000000-0000-0000-0000-000000000000", false},
		{"malformed UUID", "10.96.5.4", "worker-1", "wrong", false},
	} {
		t.Run(v.label, func(t *testing.T) {
			if (checkArgs(v.vip, v.name, v.id) == nil) != v.ok {
				t.Fatal("unexpected argument result")
			}
		})
	}
}
func TestDNS(t *testing.T) {
	for _, v := range []struct {
		label string
		ips   []string
		ok    bool
	}{
		{"exact", []string{"10.96.5.4"}, true},
		{"empty", nil, false},
		{"wrong", []string{"10.96.5.5"}, false},
		{"extra", []string{"10.96.5.4", "10.96.5.5"}, false},
		{"IPv6", []string{"10.96.5.4", "::1"}, false},
	} {
		t.Run(v.label, func(t *testing.T) {
			if (checkDNS(v.ips, "10.96.5.4") == nil) != v.ok {
				t.Fatal("unexpected DNS result")
			}
		})
	}
}
func TestRows(t *testing.T) {
	exact := &chassis{Name: "worker-1", UUID: testID}
	for _, v := range []struct {
		label string
		rows  []*chassis
		ok    bool
	}{
		{"exact", []*chassis{exact}, true}, {"absent", nil, false}, {"nil row", []*chassis{nil}, false},
		{"duplicate", []*chassis{exact, exact}, false}, {"wrong name", []*chassis{{Name: "worker-2", UUID: testID}}, false},
		{"wrong UUID", []*chassis{{Name: "worker-1", UUID: "d208364f-07ed-4571-a7bf-eeb166bde499"}}, false},
	} {
		t.Run(v.label, func(t *testing.T) {
			if (checkRows(v.rows, "worker-1", testID) == nil) != v.ok {
				t.Fatal("unexpected Chassis result")
			}
		})
	}
}
