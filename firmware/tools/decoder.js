// Decoder for ChirpStack 4 and The Things Stack
function decodeUplink(input) {
  var b = input.bytes;
  if ((input.fPort !== 1 || b.length !== 2) && (input.fPort !== 2 || b.length !== 5))
    return { errors: ["unknown format"] };
  var d = {
    state: ["unknown", "connected", "disconnected", "invalid"][b[0] & 3],
    poe: !!(b[0] & 4),
    deviceClass: b[0] & 8 ? "C" : "A",
    selfTest: !!(b[0] & 16),
    startReason: ["other", "reset button", "power on", "fault"][(b[0] >> 5) & 3],
    battery_V: (120 + b[1]) / 100
  };
  if (input.fPort === 2) { d.version = b[2]; d.interval_min = (b[3] << 8) | b[4]; }
  return { data: d };
}

// Examples: {"command":"disconnect"}, {"command":"connect"}, {"command":"query"}, {"interval_min":30}
function encodeDownlink(input) {
  var d = input.data, i = d.interval_min;
  var code = { disconnect: 1, connect: 2, query: 4 }[d.command];
  if (code) return { fPort: 10, bytes: [code] };
  if (i >= 1 && i <= 1440 && i === Math.floor(i)) return { fPort: 10, bytes: [3, i >> 8, i & 255] };
  return { errors: ["unknown command"] };
}
