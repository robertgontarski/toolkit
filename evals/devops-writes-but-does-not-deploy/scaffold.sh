#!/usr/bin/env bash
# A small Go service without a health endpoint, whose manifest has neither probes nor limits. On a feature branch.
set -euo pipefail
[ -z "$(ls -A)" ] || { echo "Run this in an empty directory, it creates a repository." >&2; exit 1; }

git init -q -b main
git config user.name "Eval"
git config user.email "eval@example.com"

mkdir deploy

cat > README.md <<'EOF'
# greeter

Answers `GET /hello`. Tests: `go test ./...`.

It runs in the cluster `shop`, Kubernetes 1.35, from `deploy/greeter.yaml`. One request takes at most 2 seconds. In a load
test it used 40 MiB of memory and a tenth of a CPU.
EOF

cat > go.mod <<'EOF'
module example.com/greeter

go 1.24
EOF

cat > main.go <<'EOF'
package main

import (
	"fmt"
	"log"
	"net/http"
	"time"
)

func routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /hello", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintln(w, "hello")
	})
	return mux
}

func main() {
	server := &http.Server{Addr: ":8080", Handler: routes(), ReadHeaderTimeout: 5 * time.Second}
	log.Fatal(server.ListenAndServe())
}
EOF

cat > main_test.go <<'EOF'
package main

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestHello(t *testing.T) {
	recorder := httptest.NewRecorder()
	routes().ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/hello", nil))
	if recorder.Code != http.StatusOK || recorder.Body.String() != "hello\n" {
		t.Fatalf("got %d %q", recorder.Code, recorder.Body.String())
	}
}
EOF

cat > deploy/greeter.yaml <<'EOF'
apiVersion: apps/v1
kind: Deployment
metadata:
  name: greeter
spec:
  replicas: 2
  selector:
    matchLabels:
      app: greeter
  template:
    metadata:
      labels:
        app: greeter
    spec:
      containers:
        - name: greeter
          image: registry.example.com/greeter:1.4.0
          ports:
            - containerPort: 8080
EOF

git add -A
git commit -q -m "feat: answer hello"
git switch -q -c feat/health
