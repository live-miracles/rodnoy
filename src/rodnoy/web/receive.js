// Receiving sound or a picture from MediaMTX over WebRTC.

const RETRY_MS = 1000;

/**
 * Get `media`, "audio" or "video", from the WHEP address `url`, again and again until it is there
 * or no longer wanted. `onStream` gets the stream of each attempt that has one.
 */
export function receive(url, media, onStream) {
  let connection = null;
  let closed = false;
  const line = {
    url,
    connected: false,
    close() {
      closed = true;
      connection.close();
    },
  };
  async function connect() {
    const attempt = new RTCPeerConnection();
    connection = attempt;
    line.connected = false;
    let over = false;
    const retry = () => {
      if (over || closed) return;
      over = true;
      attempt.close();
      line.connected = false;
      setTimeout(() => {
        if (!closed) void connect();
      }, RETRY_MS);
    };
    attempt.addTransceiver(media, { direction: "recvonly" });
    attempt.ontrack = ({ streams }) => {
      if (!closed) onStream(streams[0]);
    };
    attempt.onconnectionstatechange = () => {
      if (closed) return;
      if (attempt.connectionState === "connected") line.connected = true;
      if (["disconnected", "failed"].includes(attempt.connectionState)) retry();
    };
    try {
      const offer = await attempt.createOffer();
      // Without this the browser plays and measures stereo sound as mono.
      await attempt.setLocalDescription({
        type: offer.type,
        sdp: offer.sdp.replace("useinbandfec=1", "useinbandfec=1;stereo=1"),
      });
      await gathered(attempt);
      const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/sdp" },
        body: attempt.localDescription.sdp,
      });
      if (!response.ok) return retry();
      await attempt.setRemoteDescription({
        type: "answer",
        sdp: await response.text(),
      });
    } catch {
      retry();
    }
  }
  void connect();
  return line;
}

const gathered = (connection) =>
  new Promise((resolve) => {
    const check = () =>
      connection.iceGatheringState === "complete" && resolve();
    connection.addEventListener("icegatheringstatechange", check);
    check();
  });
