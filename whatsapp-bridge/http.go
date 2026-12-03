package main

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"strings"
	"time"

	"go.mau.fi/whatsmeow"
)

func startRESTServer(client *whatsmeow.Client, store *MessageStore) (*http.Server, error) {
	port := os.Getenv("CONDUIT_BRIDGE_PORT")
	if port == "" {
		port = "8080"
	}
	listener, err := net.Listen("tcp4", net.JoinHostPort("127.0.0.1", port))
	if err != nil {
		return nil, err
	}
	address := listener.Addr().String()
	server := &http.Server{
		Handler:           bridgeHandler(client, store, address),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		IdleTimeout:       30 * time.Second,
	}
	log.Printf("Conduit bridge listening at http://%s", address)
	go func() {
		if err := server.Serve(listener); err != nil && err != http.ErrServerClosed {
			log.Printf("Bridge API: %v", err)
		}
	}()
	return server, nil
}

func bridgeHandler(client *whatsmeow.Client, store *MessageStore, address string) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/status", func(w http.ResponseWriter, r *http.Request) {
		state := "disconnected"
		if client.IsConnected() && client.IsLoggedIn() {
			state = "connected"
		} else if client.IsConnected() {
			state = "pairing"
		}
		writeJSON(w, http.StatusOK, map[string]string{"state": state})
	})
	mux.HandleFunc("POST /api/send", func(w http.ResponseWriter, r *http.Request) {
		var req SendMessageRequest
		if !decodeJSON(w, r, &req) {
			return
		}
		req.Recipient = strings.TrimSpace(req.Recipient)
		if req.Recipient == "" || (strings.TrimSpace(req.Message) == "" && req.MediaPath == "") {
			writeJSON(w, 400, SendMessageResponse{Message: "Provide a recipient and message or media path."})
			return
		}
		if !client.IsConnected() || !client.IsLoggedIn() {
			writeJSON(w, 503, SendMessageResponse{Message: "WhatsApp is disconnected."})
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 30*time.Second)
		defer cancel()
		success, message := sendWhatsAppMessage(ctx, client, store, req.Recipient, req.Message, req.MediaPath)
		status := http.StatusOK
		if !success {
			status = http.StatusBadGateway
		}
		writeJSON(w, status, SendMessageResponse{Success: success, Message: message})
	})
	mux.HandleFunc("POST /api/download", func(w http.ResponseWriter, r *http.Request) {
		var req DownloadMediaRequest
		if !decodeJSON(w, r, &req) {
			return
		}
		if req.MessageID == "" || req.ChatJID == "" {
			writeJSON(w, 400, DownloadMediaResponse{Message: "Message ID and conversation ID are required."})
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 30*time.Second)
		defer cancel()
		success, mediaType, filename, path, err := downloadMedia(ctx, client, store, req.MessageID, req.ChatJID)
		if err != nil || !success {
			writeJSON(w, 502, DownloadMediaResponse{Message: "Could not download media. Check the connection and attachment availability."})
			return
		}
		writeJSON(w, 200, DownloadMediaResponse{
			Success: true, Message: fmt.Sprintf("Downloaded %s.", mediaType), Filename: filename, Path: path,
		})
	})
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, port, _ := net.SplitHostPort(address)
		if (r.Host != address && r.Host != net.JoinHostPort("localhost", port)) || r.Header.Get("Origin") != "" {
			writeJSON(w, 403, SendMessageResponse{Message: "Use a local API client."})
			return
		}
		mux.ServeHTTP(w, r)
	})
}

func decodeJSON(w http.ResponseWriter, r *http.Request, target any) bool {
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 65536)).Decode(target); err != nil {
		writeJSON(w, 400, SendMessageResponse{Message: "Invalid request body."})
		return false
	}
	return true
}

func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
