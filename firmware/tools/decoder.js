// Decoder for ChirpStack 4 and The Things Stack
function decodeUplink(input) {
  var b = input.bytes;
  if (input.fPort === 11 && b.length === 6 && b[0] === 1)     // firmware update, answered by tools/ota_update.py
    return { data: {
      update: ["idle", "receiving", "ready", "failed"][b[1] >> 4] || "invalid",
      updateError: ["none", "format", "too large", "wrong variant", "version not newer", "checksum", "signature", "flash",
                    "timeout", "aborted", "too many transfers"][b[1] & 15] || "unknown",
      updateVersion: (b[2] << 8) | b[3],
      nextFragment: (b[4] << 8) | b[5]
    } };
  if ((input.fPort !== 1 || b.length !== 2) && (input.fPort !== 2 || b.length !== 7))
    return { errors: ["unknown format"] };
  var d = {
    state: ["unknown", "connected", "disconnected", "invalid"][b[0] & 3],
    poe: !!(b[0] & 4),
    deviceClass: b[0] & 8 ? "C" : "A",
    selfTest: !!(b[0] & 16),
    startReason: ["other", "reset button", "power on", "fault"][(b[0] >> 5) & 3],
    timedReconnect: !!(b[0] & 128),
    battery_V: (120 + b[1]) / 100
  };
  if (input.fPort === 2) { d.version = b[2]; d.interval_min = (b[3] << 8) | b[4]; d.reconnect_min = (b[5] << 8) | b[6]; }
  return { data: d };
}

// Examples: {"command":"disconnect"}, {"command":"connect"}, {"command":"query"}, {"interval_min":30},
// {"command":"disconnect","reconnect_min":60} = disconnect now, reconnect automatically after 60 minutes
function encodeDownlink(input) {
  var d = input.data, i = d.interval_min, r = d.reconnect_min;
  var whole = function (v) { return v >= 1 && v <= 1440 && v === Math.floor(v); };
  if (d.command === "disconnect" && r !== undefined)
    return whole(r) ? { fPort: 10, bytes: [3, r >> 8, r & 255] } : { errors: ["reconnect_min must be 1 to 1440"] };
  var code = { disconnect: 1, connect: 2, query: 5 }[d.command];
  if (code) return { fPort: 10, bytes: [code] };
  if (whole(i)) return { fPort: 10, bytes: [4, i >> 8, i & 255] };
  return { errors: ["unknown command"] };
}
