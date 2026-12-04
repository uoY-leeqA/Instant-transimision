//go:build darwin

package main

import (
	"os/exec"
	"path/filepath"
)

func resolveInstall(executable string) (python, project, packages string, err error) {
	resources := filepath.Join(filepath.Dir(executable), "..", "Resources")
	return filepath.Join(resources, "runtime", "bin", "python3.11"),
		filepath.Join(resources, "project"), filepath.Join(resources, "packages"), nil
}

func showError(message string) {
	const script = "on run argv\n display alert \"Instant Transmission\" message (item 1 of argv) as critical\nend run"
	_ = exec.Command("/usr/bin/osascript", "-e", script, message).Run()
}
