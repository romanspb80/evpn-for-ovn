package ovnnb

import "github.com/ovn-kubernetes/libovsdb/model"

// RuntimeDatabaseModel includes only the NB tables used by the EVPN runtimes.
func RuntimeDatabaseModel() (model.ClientDBModel, error) {
	return model.NewClientDBModel("OVN_Northbound", map[string]model.Model{
		"Logical_Switch":      &LogicalSwitch{},
		"Logical_Switch_Port": &LogicalSwitchPort{},
	})
}
