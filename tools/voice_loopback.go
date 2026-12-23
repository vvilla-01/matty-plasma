// Local-only Pion peer for check_voice.py. The script adds the plugin functions.
package main

import (
	"encoding/json"
	"fmt"
	"github.com/pion/ice/v4"
	"github.com/pion/interceptor"
	"github.com/pion/logging"
	"github.com/pion/rtp"
	"github.com/pion/sdp/v3"
	"github.com/pion/webrtc/v4"
	"io"
	"net"
	"os"
	"strings"
	"time"
)

const voiceOpusPayloadType = 111
const voiceMostCandidates = 16
const voiceMostReceiveSections = 8

func check(e error) {
	if e != nil {
		panic(e)
	}
}

func main() {
	var req struct{ Offer string }
	check(json.NewDecoder(os.Stdin).Decode(&req))
	n, ok := voiceOfferShape(req.Offer)
	if !ok || n != 4 {
		panic("bad offer")
	}
	for _, line := range strings.Split(req.Offer, "\n") {
		if strings.HasPrefix(line, "a=candidate:") && !strings.Contains(line, " 127.0.0.1 ") {
			panic("Only loopback candidates allowed")
		}
	}
	conn, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	check(err)
	defer conn.Close()
	mux := webrtc.NewICEUDPMux(voiceSilentLogs.NewLogger("local"), conn)
	defer mux.Close()
	listener, err := net.ListenTCP("tcp4", &net.TCPAddr{IP: net.IPv4(127, 0, 0, 1)})
	check(err)
	tcp := webrtc.NewICETCPMux(voiceSilentLogs.NewLogger("local"), listener, 8)
	defer tcp.Close()
	api, err := newVoiceAPI(mux, tcp, []string{"127.0.0.1"})
	check(err)
	pc, err := api.NewPeerConnection(webrtc.Configuration{})
	check(err)
	defer pc.Close()
	pc.OnDataChannel(func(dc *webrtc.DataChannel) {
		if dc.Label() != "voice" {
			panic("Unexpected channel")
		}
		dc.OnOpen(func() {
			check(dc.SendText(`{"self":{"channel":2,"muted":false,"suppressed":false,"selfMuted":false,"selfDeafened":false}}`))
		})
	})
	tracks := make([]*webrtc.TrackLocalStaticRTP, 0, 4)
	done := make(chan bool, 1)
	pc.OnTrack(func(track *webrtc.TrackRemote, r *webrtc.RTPReceiver) {
		var heard, quiet int
		for {
			packet, _, err := track.ReadRTP()
			if err != nil {
				return
			}
			raw := packet.GetExtension(1)
			if raw == nil {
				panic("Missing RFC6464 extension")
			}
			level := rtp.AudioLevelExtension{}
			check(level.Unmarshal(raw))
			if level.Level < 40 {
				heard++
			} else if heard > 10 {
				quiet++
			}
			for _, out := range tracks {
				pkt := *packet
				pkt.Extension = false
				pkt.Extensions = nil
				_ = out.WriteRTP(&pkt)
			}
			if heard > 10 && quiet > 10 {
				fmt.Fprintf(os.Stderr, "Received %d audible Opus packets and %d silent packets after mute.\n", heard, quiet)
				done <- true
				return
			}
		}
	})
	check(pc.SetRemoteDescription(webrtc.SessionDescription{Type: webrtc.SDPTypeOffer, SDP: req.Offer}))
	for i := 0; i < n; i++ {
		t, err := webrtc.NewTrackLocalStaticRTP(voiceOpusCapability, fmt.Sprintf("voice-%d", i), "voice")
		check(err)
		_, err = pc.AddTrack(t)
		check(err)
		tracks = append(tracks, t)
	}
	answer, err := pc.CreateAnswer(nil)
	check(err)
	ready := webrtc.GatheringCompletePromise(pc)
	check(pc.SetLocalDescription(answer))
	<-ready
	check(json.NewEncoder(os.Stdout).Encode(map[string]string{"answer": pc.LocalDescription().SDP}))
	select {
	case <-done:
		time.Sleep(500 * time.Millisecond)
	case <-time.After(10 * time.Second):
		panic("RTP timeout")
	}
}
