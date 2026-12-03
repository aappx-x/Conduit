package main

import (
	"context"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/store/sqlstore"
)

func TestBridgeOffline(t *testing.T) {
	t.Chdir(t.TempDir())
	store, err := NewMessageStore()
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	container, err := sqlstore.New(context.Background(), "sqlite3", "file:store/test-session.db?_foreign_keys=on", nil)
	if err != nil {
		t.Fatal(err)
	}
	defer container.Close()
	client := whatsmeow.NewClient(container.NewDevice(), nil)
	const address = "127.0.0.1:8080"
	handler := bridgeHandler(client, store, address)
	tests := []struct {
		method, path, host, origin, body, contains string
		status                                     int
	}{
		{"GET", "/api/status", address, "", "", "disconnected", 200},
		{"POST", "/api/send", address, "", `{"recipient":"fixture","message":"hello"}`, "disconnected", 503},
		{"POST", "/api/send", address, "", `{"recipient":"fixture","message":" "}`, "Provide", 400},
		{"POST", "/api/download", address, "", `{"chat_jid":"fixture"}`, "required", 400},
		{"POST", "/api/send", address, "https://example.test", "{}", "local", 403},
		{"GET", "/api/status", "example.test", "", "", "local", 403},
	}
	for _, test := range tests {
		request := httptest.NewRequest(test.method, test.path, strings.NewReader(test.body))
		request.Host = test.host
		request.Header.Set("Origin", test.origin)
		response := httptest.NewRecorder()
		handler.ServeHTTP(response, request)
		if response.Code != test.status || !strings.Contains(response.Body.String(), test.contains) {
			t.Errorf("%s %s: got %d %s", test.method, test.path, response.Code, response.Body)
		}
	}
}

func TestStoreChatKeepsLatestTime(t *testing.T) {
	t.Chdir(t.TempDir())
	store, err := NewMessageStore()
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	latest := time.Date(2026, time.December, 3, 12, 0, 0, 0, time.UTC)
	if err := store.StoreChat("fixture", "Sample", latest); err != nil {
		t.Fatal(err)
	}
	if err := store.StoreChat("fixture", "", latest.Add(-time.Hour)); err != nil {
		t.Fatal(err)
	}
	var name string
	var last time.Time
	if err := store.db.QueryRow("SELECT name, last_message_time FROM chats").Scan(&name, &last); err != nil {
		t.Fatal(err)
	}
	if name != "Sample" || !latest.Equal(last) {
		t.Fatalf("stored %q at %v", name, last)
	}
}
