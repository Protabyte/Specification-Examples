// WeatherByZip: synthetic loopback teaching service, standard library only.
package main

import (
	"encoding/json"
	"fmt"
	"io"
	"log"
	"math"
	"net"
	"net/http"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

const providerBudget = 2 * time.Second
var portPattern = regexp.MustCompile("^[0-9]+$")
var zipPattern = regexp.MustCompile("^[0-9]{5}$")
var providerPattern = regexp.MustCompile("^http://127\\.0\\.0\\.1:([0-9]+)$")

type config struct {
	port uint64
	provider string
	now uint64
}

func parsePort(s string) (uint64, error) {
	if !portPattern.MatchString(s) {
		return 0, fmt.Errorf("invalid port")
	}
	p, err := strconv.ParseUint(s, 10, 16)
	if err != nil || p == 0 {
		return 0, fmt.Errorf("invalid port")
	}
	return p, nil
}

func readConfig() (config, error) {
	port, err := parsePort(os.Getenv("WEATHER_PORT"))
	if err != nil {
		return config{}, fmt.Errorf("invalid WEATHER_PORT")
	}
	m := providerPattern.FindStringSubmatch(os.Getenv("WEATHER_PROVIDER_URL"))
	if len(m) != 2 {
		return config{}, fmt.Errorf("invalid WEATHER_PROVIDER_URL")
	}
	providerPort, err := parsePort(m[1])
	if err != nil {
		return config{}, fmt.Errorf("invalid WEATHER_PROVIDER_URL")
	}
	nowText := os.Getenv("WEATHER_NOW")
	if !portPattern.MatchString(nowText) {
		return config{}, fmt.Errorf("invalid WEATHER_NOW")
	}
	now, err := strconv.ParseUint(nowText, 10, 64)
	if err != nil {
		return config{}, fmt.Errorf("invalid WEATHER_NOW")
	}
	return config{port, fmt.Sprintf("http://127.0.0.1:%d", providerPort), now}, nil
}

type observation struct {
	ZipCode string `json:"zipCode"`
	Location string `json:"location"`
	Temperature int64 `json:"temperature"`
	Unit string `json:"unit"`
	Conditions string `json:"conditions"`
	ObservedAt uint64 `json:"observedAt"`
	Source string `json:"source"`
}

func fieldString(obj map[string]any, key string) (string, bool) {
	v, ok := obj[key].(string)
	return v, ok
}

func fieldInteger(obj map[string]any, key string, low, high float64) (int64, bool) {
	n, ok := obj[key].(json.Number)
	if !ok {
		return 0, false
	}
	f, err := n.Float64()
	if err != nil || math.IsNaN(f) || math.IsInf(f, 0) || math.Trunc(f) != f || f < low || f > high {
		return 0, false
	}
	return int64(f), true
}

func decodeObservation(body io.Reader, zip string) (observation, bool) {
	// Only small synthetic provider bodies are in scope.
	dec := json.NewDecoder(body)
	dec.UseNumber()
	var obj map[string]any
	if err := dec.Decode(&obj); err != nil || obj == nil {
		return observation{}, false
	}
	// Reject trailing non-whitespace JSON or other contents.
	var extra any
	if err := dec.Decode(&extra); err != io.EOF {
		return observation{}, false
	}
	z, zOK := fieldString(obj, "zipCode")
	location, lOK := fieldString(obj, "location")
	conditions, cOK := fieldString(obj, "conditions")
	source, sOK := fieldString(obj, "source")
	temp, tOK := fieldInteger(obj, "temperature", -150, 150)
	observed, oOK := fieldInteger(obj, "observedAt", 0, 4102444800)
	if !zOK || z != zip || !lOK || strings.TrimSpace(location) == "" || !cOK ||
		!sOK || source != "synthetic-weather" || !tOK || !oOK {
		return observation{}, false
	}
	switch conditions {
	case "clear", "cloudy", "rain", "snow", "fog":
	default:
		return observation{}, false
	}
	return observation{z, location, temp, "F", conditions, uint64(observed), source}, true
}

func writeJSON(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}

func fail(w http.ResponseWriter, status int, code string) {
	writeJSON(w, status, map[string]any{"error": map[string]string{"code": code}})
}

func handler(c config, client *http.Client) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		path, _, hasQuery := strings.Cut(r.RequestURI, "?")
		if !strings.HasPrefix(path, "/weather/") {
			fail(w, 404, "NOT_FOUND")
			return
		}
		if r.Method != http.MethodGet {
			fail(w, 405, "METHOD_NOT_ALLOWED")
			return
		}
		zip := strings.TrimPrefix(path, "/weather/")
		if hasQuery || !zipPattern.MatchString(zip) {
			fail(w, 400, "INVALID_ZIP")
			return
		}

		req, err := http.NewRequestWithContext(r.Context(), http.MethodGet, c.provider+"/observations/"+zip, nil)
		if err != nil {
			fail(w, 503, "PROVIDER_UNAVAILABLE")
			return
		}
		resp, err := client.Do(req)
		if err != nil {
			fail(w, 503, "PROVIDER_UNAVAILABLE")
			return
		}
		defer resp.Body.Close()
		if resp.StatusCode == http.StatusNotFound {
			fail(w, 404, "UNKNOWN_ZIP")
			return
		}
		if resp.StatusCode != http.StatusOK {
			fail(w, 503, "PROVIDER_UNAVAILABLE")
			return
		}
		// Separate transport/body read failures from a successfully read invalid payload.
		payload, err := io.ReadAll(resp.Body)
		if err != nil {
			fail(w, 503, "PROVIDER_UNAVAILABLE")
			return
		}
		if !utf8.Valid(payload) {
			fail(w, 502, "INVALID_PROVIDER_DATA")
			return
		}
		obs, ok := decodeObservation(strings.NewReader(string(payload)), zip)
		if !ok || obs.ObservedAt > c.now {
			fail(w, 502, "INVALID_PROVIDER_DATA")
			return
		}
		if c.now-obs.ObservedAt > 900 {
			fail(w, 503, "STALE_OBSERVATION")
			return
		}
		writeJSON(w, 200, obs)
	})
}

func main() {
	c, err := readConfig()
	if err != nil {
		log.Fatal(err)
	}
	client := &http.Client{
		Timeout: providerBudget,
		Transport: &http.Transport{
			// Explicitly no environment proxy and no reused upstream connection
			// (prevents retries on stale pooled connections).
			Proxy: nil,
			DialContext: (&net.Dialer{Timeout: providerBudget}).DialContext,
			DisableKeepAlives: true,
		},
		CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}
	server := &http.Server{
		Addr: fmt.Sprintf("127.0.0.1:%d", c.port),
		Handler: handler(c, client),
		ReadHeaderTimeout: 5*time.Second,
	}
	if err := server.ListenAndServe(); err != nil {
		log.Fatal(err)
	}
}
