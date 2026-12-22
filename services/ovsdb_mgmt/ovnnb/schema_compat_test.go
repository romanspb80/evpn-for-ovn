package ovnnb

import (
	"encoding/json"
	"os"
	"strings"
	"testing"

	"github.com/ovn-kubernetes/libovsdb/model"
	"github.com/ovn-kubernetes/libovsdb/ovsdb"
)

func TestRuntimeModelAgainstOVNSchema(t *testing.T) {
	path := os.Getenv("EVPN_TEST_OVN_NB_SCHEMA")
	if path == "" {
		t.Skip("set EVPN_TEST_OVN_NB_SCHEMA to an OVN Northbound schema")
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var schema ovsdb.DatabaseSchema
	if err := json.Unmarshal(data, &schema); err != nil {
		t.Fatal(err)
	}
	runtimeModel, err := RuntimeDatabaseModel()
	if err != nil {
		t.Fatal(err)
	}
	if _, errs := model.NewDatabaseModel(schema, runtimeModel); len(errs) != 0 {
		t.Fatalf("runtime model is incompatible with OVN schema %s: %v", schema.Version, errs)
	}
}

func TestRuntimeModelRejectsOnlyIncompatibleUsedTables(t *testing.T) {
	runtimeModel, err := RuntimeDatabaseModel()
	if err != nil {
		t.Fatal(err)
	}
	fullModel, err := FullDatabaseModel()
	if err != nil {
		t.Fatal(err)
	}
	s := Schema()
	delete(s.Tables["Address_Set"].Columns, "options")
	if _, errs := model.NewDatabaseModel(s, fullModel); len(errs) == 0 {
		t.Fatal("full model unexpectedly accepted an incompatible unused table")
	}
	if _, errs := model.NewDatabaseModel(s, runtimeModel); len(errs) != 0 {
		t.Fatalf("runtime model rejected an incompatible unused table: %v", errs)
	}
	delete(s.Tables["Logical_Switch_Port"].Columns, "external_ids")
	if _, errs := model.NewDatabaseModel(s, runtimeModel); len(errs) == 0 {
		t.Fatal("runtime model accepted an incompatible used table")
	}
}

func TestNorthboundSchemaTracksPinnedRelease(t *testing.T) {
	if _, err := FullDatabaseModel(); err != nil {
		t.Fatalf("FullDatabaseModel() returned unexpected error: %v", err)
	}

	if !strings.Contains(schema, "\"name\": \"OVN_Northbound\"") {
		t.Fatalf("schema name drifted from OVN Northbound: %s", schema[:200])
	}

	if !strings.Contains(schema, "\"version\": \"7.19.0\"") {
		t.Fatalf("OVN schema version drifted from v26.09.0: %s", schema[:200])
	}

	// Representative columns from the OVN v26.09.0 NB schema; if these disappear,
	// the generated model is no longer aligned with the pinned runtime baseline.
	for _, needle := range []string{"\"dhcp_relay\"", "\"sample_est\"", "\"sample_new\"", "\"status\""} {
		if !strings.Contains(schema, needle) {
			t.Fatalf("OVN schema is missing expected field %q: %s", needle, schema[:200])
		}
	}

	var lrp LogicalRouterPort
	if lrp.DhcpRelay != nil {
		t.Fatal("LogicalRouterPort.DhcpRelay should be nil when zero-valued; compiler check ensures field exists")
	}

	var acl ACL
	_ = acl.Tier
	_ = acl.SampleEst
	_ = acl.SampleNew
}
