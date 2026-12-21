#!/usr/bin/env python3
"""Exercise the microphone and speaker pipelines against Matty Plugin's Pion setup.

Uses the voice_offer validator and Pion settings in a trusted local plugin checkout.
Never points a media device at physical hardware or a peer outside 127.0.0.1.
"""

import argparse
import json
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent


def build(repo, temp):
    for filename in ("go.mod", "go.sum"):
        shutil.copyfile(repo / filename, temp / filename)
    rtc = (repo / "server" / "voice_rtc.go").read_text()
    # Read pure offer checks and media settings directly from the companion
    # source. Fail on changes in their boundaries instead of testing stale code.
    code = (TOOLS / "voice_loopback.go").read_text()
    for start, stop in [
        (
            "var voiceOpusCapability",
            "// ---------------------------------------------------------------- addresses",
        ),
        ("func newVoiceAPI", "// answer makes"),
    ]:
        first = rtc.index(start)
        code += "\n" + rtc[first : rtc.index(stop, first)]
    (temp / "main.go").write_text(code)
    executable = temp / "loopback"
    subprocess.run(["go", "build", "-mod=readonly", "-o", str(executable), "."], cwd=temp, check=True)
    return executable


def synthetic_peer():
    sys.path.insert(0, str(TOOLS.parent))
    from matty import voice_peer as media

    media.load_gst()
    import gi

    gi.require_version("Nice", "0.1")
    from gi.repository import Nice

    media.PIPELINE = media.PIPELINE.split("! pulsesink")[0] + "! fakesink async=false sync=true"
    media.PIPELINE = media.PIPELINE.replace(
        "pulsesrc name=mic client-name=Matty provide-clock=false",
        "audiotestsrc name=mic wave=sine is-live=true samplesperbuffer=960",
    )
    if "pulsesrc" in media.PIPELINE or "pulsesink" in media.PIPELINE:
        raise RuntimeError("The pipeline has changed. Check device isolation.")
    peer = media.Peer()
    address = Nice.Address.new()
    if not address.set_from_string("127.0.0.1") or not peer.ice.get_property("agent").add_local_address(
        address
    ):
        raise RuntimeError("Cannot bind ICE to loopback")
    audible = 0

    def probe(pad, info):
        nonlocal audible
        buf = info.get_buffer()
        if any(buf.extract_dup(0, buf.get_size())):
            audible += 1
        return media.Gst.PadProbeReturn.OK

    pad = peer.pipeline.get_by_name("output").get_static_pad("src")
    pad.add_probe(media.Gst.PadProbeType.BUFFER, probe)
    peer.run()
    if audible < 5 or peer.speakers:
        raise RuntimeError("Expected audio from four return tracks")
    print(f"Mixed four voice tracks with {audible} non-silent output buffers.", file=sys.stderr)


def write(process, message):
    process.stdin.write(json.dumps(message).encode() + b"\n")
    process.stdin.flush()


def read(process):
    if not select.select([process.stdout], [], [], 6)[0]:
        raise TimeoutError("No reply from local peer")
    return json.loads(process.stdout.readline())


def exchange(client, server):
    offer = read(client)
    if "offer" not in offer:
        raise RuntimeError(offer.get("error", "Expected WebRTC offer"))
    write(server, offer)
    answer = read(server)
    if any(
        " 127.0.0.1 " not in row for row in answer["answer"].splitlines() if row.startswith("a=candidate:")
    ):
        raise RuntimeError("Server supplied a non-loopback candidate")
    write(client, dict(answer, local=True))
    greeting = json.loads(read(client)["signal"])
    if greeting.get("self", {}).get("channel") != 2:
        raise RuntimeError("Missing voice data-channel greeting")
    time.sleep(0.2)
    write(client, {"mic": True})
    time.sleep(1.6)
    write(client, {"mic": False})
    time.sleep(1.0)
    client.stdin.close()
    if client.wait(3) or server.wait(3):
        raise RuntimeError("The voice test did not complete successfully")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", type=Path, help="Trusted local matty-plugin source checkout")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        binary = build(args.plugin, Path(temp))
        command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--synthetic-peer"]
        with (
            subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as client,
            subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server,
        ):
            try:
                exchange(client, server)
            finally:
                for process in (client, server):
                    if process.poll() is None:
                        process.kill()
    print("Matty Plugin loopback passed.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--synthetic-peer"]:
        synthetic_peer()
    else:
        main()
