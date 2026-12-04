//go:build windows

package main

import (
	"archive/zip"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"syscall"
	"unsafe"
)

const trailerLength = 40

func resolveInstall(executable string) (python, project, packages string, err error) {
	file, err := os.Open(executable)
	if err != nil {
		return "", "", "", err
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil {
		return "", "", "", err
	}
	if info.Size() <= trailerLength {
		return "", "", "", errors.New("The Instant Transmission download is incomplete.")
	}

	var trailer [trailerLength]byte
	if _, err := file.ReadAt(trailer[:], info.Size()-trailerLength); err != nil {
		return "", "", "", err
	}
	length := int64(binary.LittleEndian.Uint64(trailer[:8]))
	offset := info.Size() - trailerLength - length
	if string(trailer[32:]) != "INSTTRNS" || length <= 0 || offset <= 0 {
		return "", "", "", errors.New("The Instant Transmission download is incomplete.")
	}

	cache, err := os.UserCacheDir()
	if err != nil {
		return "", "", "", err
	}
	root := filepath.Join(cache, "Instant Transmission")
	version := hex.EncodeToString(trailer[8:20])
	destination := filepath.Join(root, version)
	if _, err := os.Stat(filepath.Join(destination, "ready")); err != nil {
		if err := install(file, offset, length, root, destination); err != nil {
			return "", "", "", fmt.Errorf("Unable to unpack Instant Transmission: %w", err)
		}
	}
	return filepath.Join(destination, "runtime", "pythonw.exe"),
		filepath.Join(destination, "project"), filepath.Join(destination, "packages"), nil
}

func install(file *os.File, offset, length int64, root, destination string) error {
	archive, err := zip.NewReader(io.NewSectionReader(file, offset, length), length)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(root, 0700); err != nil {
		return err
	}
	staging, err := os.MkdirTemp(root, "unpacking-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(staging)
	for _, entry := range archive.File {
		if !filepath.IsLocal(entry.Name) {
			return fmt.Errorf("Unexpected install path %q", entry.Name)
		}
		if err := extract(staging, entry); err != nil {
			return err
		}
	}
	if err := os.WriteFile(filepath.Join(staging, "ready"), nil, 0600); err != nil {
		return err
	}
	if err := os.Rename(staging, destination); err != nil {
		if _, installed := os.Stat(filepath.Join(destination, "ready")); installed == nil {
			return nil
		}
		return err
	}
	return nil
}

func extract(root string, entry *zip.File) error {
	destination := filepath.Join(root, filepath.FromSlash(entry.Name))
	if entry.FileInfo().IsDir() {
		return os.MkdirAll(destination, 0700)
	}
	if err := os.MkdirAll(filepath.Dir(destination), 0700); err != nil {
		return err
	}
	input, err := entry.Open()
	if err != nil {
		return err
	}
	defer input.Close()
	output, err := os.Create(destination)
	if err != nil {
		return err
	}
	_, copyErr := io.Copy(output, input)
	closeErr := output.Close()
	return errors.Join(copyErr, closeErr)
}

func showError(message string) {
	title, _ := syscall.UTF16PtrFromString("Instant Transmission")
	body, _ := syscall.UTF16PtrFromString(message)
	dialog := syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")
	dialog.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), 0x10)
}
