package main

import (
	"crypto/sha256"
	"fmt"
	"os"
	"path/filepath"
	"github.com/romanspb80/evpn-for-ovn/pkg/ownership"
	"encoding/hex"
)

func main() {
	// Create a test directory
	testDir := filepath.Join(os.TempDir(), "test-ownership-"+fmt.Sprintf("%d", os.Getpid()))
	os.MkdirAll(testDir, 0755)
	defer os.RemoveAll(testDir)

	fmt.Printf("Test directory: %s\n", testDir)

	// Test: Pre-created empty directory with correct permissions
	dir1 := filepath.Join(testDir, "fresh")
	os.MkdirAll(dir1, 0700)
	fmt.Println("\nTest: Pre-created empty directory with 0700 perms")

	digest := sha256.Sum256([]byte("test-config"))
	domain := ownership.Domain{
		InstallationUID: "7b2caa55-3f84-43ad-99e9-dcaad600a6ac",
		NodeUID: "46b08606-9b26-4098-90d7-02c14098122b",
		BootID: "12345678-1234-1234-1234-123456789012",
		NetworkNamespace: "default",
		ConfigDigest: hex.EncodeToString(digest[:]),
	}

	j, err := ownership.Open(dir1, domain, true)
	if err != nil {
		fmt.Printf("ERROR: %v\n", err)
		os.Exit(1)
	}
	defer j.Close()
	fmt.Println("SUCCESS: ownership.Open() completed")

	// Check files
	files, _ := os.ReadDir(dir1)
	fmt.Printf("Files in directory: %d\n", len(files))
	for _, f := range files {
		fmt.Printf("  - %s\n", f.Name())
	}
}
