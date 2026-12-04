package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
)

func main() {
	if err := launch(); err != nil {
		showError(err.Error())
		os.Exit(1)
	}
}

func launch() error {
	data, err := os.UserConfigDir()
	if err != nil {
		return err
	}
	data = filepath.Join(data, "Instant Transmission")
	if err := os.MkdirAll(data, 0700); err != nil {
		return err
	}
	executable, err := os.Executable()
	if err != nil {
		return err
	}
	python, project, packages, err := resolveInstall(executable)
	if err != nil {
		return err
	}
	logPath := filepath.Join(data, "launch.log")
	log, err := os.Create(logPath)
	if err != nil {
		return err
	}
	defer log.Close()

	command := exec.Command(python, filepath.Join(project, "run.py"))
	command.Dir = project
	command.Env = append(os.Environ(),
		"INSTANT_TRANSMISSION_DATA_DIR="+data,
		"INSTANT_TRANSMISSION_LAUNCHER="+executable,
		"PYTHONPATH="+packages,
		"PYTHONNOUSERSITE=1",
		"PYTHONDONTWRITEBYTECODE=1",
		"PYGAME_HIDE_SUPPORT_PROMPT=1",
	)
	command.Stdout, command.Stderr = log, log
	if err := command.Run(); err != nil {
		return fmt.Errorf("Instant Transmission could not start (%v). Details are in %s", err, logPath)
	}
	return nil
}
