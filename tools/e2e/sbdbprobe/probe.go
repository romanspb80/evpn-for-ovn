// R7 engineering-only read-only SBDB probe. No monitor, mutation, or fallback.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"os"
	"sort"
	"time"

	"github.com/ovn-kubernetes/libovsdb/client"
	"github.com/ovn-kubernetes/libovsdb/model"
	"github.com/ovn-kubernetes/libovsdb/ovsdb"
)

type report struct {
	Schema       string     `json:"schema"`
	Status       string     `json:"status"`
	Endpoint     string     `json:"endpoint"`
	ExpectedVIP  string     `json:"expectedVIP"`
	ExpectedName string     `json:"expectedName"`
	ExpectedUUID string     `json:"expectedUUID"`
	DNSAddresses []string   `json:"dnsAddresses"`
	DNSStatus    string     `json:"dnsStatus"`
	SBDBStatus   string     `json:"sbdbStatus"`
	Rows         []*chassis `json:"rows"`
	Error        string     `json:"error,omitempty"`
}

func probe(ctx context.Context, r *report) error {
	if err := checkArgs(r.ExpectedVIP, r.ExpectedName, r.ExpectedUUID); err != nil {
		return err
	}
	r.DNSStatus = "FAILED"
	ips, err := net.DefaultResolver.LookupIPAddr(ctx, serviceDNS)
	if err != nil {
		return fmt.Errorf("Go DNS lookup: %w", err)
	}
	seen := map[string]bool{}
	for _, ip := range ips {
		seen[ip.String()] = true
	}
	for ip := range seen {
		r.DNSAddresses = append(r.DNSAddresses, ip)
	}
	sort.Strings(r.DNSAddresses)
	if err := checkDNS(r.DNSAddresses, r.ExpectedVIP); err != nil {
		return err
	}
	r.DNSStatus = "PASS"
	r.SBDBStatus = "FAILED"
	m, err := model.NewClientDBModel("OVN_Southbound", map[string]model.Model{"Chassis": &chassis{}})
	if err != nil {
		return fmt.Errorf("client model: %w", err)
	}
	c, err := client.NewOVSDBClient(m, client.WithEndpoint(r.Endpoint))
	if err != nil {
		return fmt.Errorf("create libovsdb client: %w", err)
	}
	defer c.Close()
	if err := c.Connect(ctx); err != nil {
		return fmt.Errorf("libovsdb Connect: %w", err)
	}
	// Deliberately use the DNS endpoint itself, not the previously resolved VIP.
	ops := []ovsdb.Operation{{Op: ovsdb.OperationSelect, Table: "Chassis", Columns: []string{"_uuid", "name"}, Where: []ovsdb.Condition{{Column: "name", Function: ovsdb.ConditionEqual, Value: r.ExpectedName}}}}
	ovsdb.SetCorrelationID(&ops[0], "engineering-sbdb-read")
	results, err := c.Transact(ctx, ops...)
	if err != nil {
		return fmt.Errorf("Chassis SELECT: %w", err)
	}
	if len(results) != 1 || results[0].Error != "" {
		return fmt.Errorf("incomplete/failed Chassis SELECT: %v", results)
	}
	if err := c.GetSelectResults(ops, results, &r.Rows); err != nil {
		return fmt.Errorf("decode Chassis SELECT: %w", err)
	}
	if err := checkRows(r.Rows, r.ExpectedName, r.ExpectedUUID); err != nil {
		return err
	}
	r.SBDBStatus = "PASS"
	return nil
}

func main() {
	r := report{Schema: "engineering-sbdb-dns-probe-v1", Status: "FAILED", Endpoint: fmt.Sprintf("tcp:%s:%d", serviceDNS, servicePort), DNSStatus: "NOT_RUN", SBDBStatus: "NOT_RUN", DNSAddresses: []string{}, Rows: []*chassis{}}
	if len(os.Args) != 4 {
		r.Error = "usage: sbdb-probe EXPECTED_SERVICE_IPV4 CHASSIS_NAME CHASSIS_UUID"
	} else {
		r.ExpectedVIP, r.ExpectedName, r.ExpectedUUID = os.Args[1], os.Args[2], os.Args[3]
		ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
		err := probe(ctx, &r)
		cancel()
		if err != nil {
			r.Error = err.Error()
		} else {
			r.Status = "PASS"
		}
	}
	if err := json.NewEncoder(os.Stdout).Encode(r); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if r.Status != "PASS" {
		os.Exit(1)
	}
}
