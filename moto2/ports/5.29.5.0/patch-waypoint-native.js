'use strict';
// Only for the original Waze 5.29.5.0 ARM64 split. Work on a private staging copy.
const {createHash} = require('node:crypto');
const {readFileSync, writeFileSync} = require('node:fs');
const path = process.argv[2];
const library = readFileSync(path);
const expectedHash = '5e29e7c4dfa344e8fbae91f5a1b5a4e58e1c2cf534bad7bc7d0a72f97ba8a6e8';
if (createHash('sha256').update(library).digest('hex') !== expectedHash) {
    throw new Error('Expected the original 5.29.5.0 ARM64 library');
}
const reroute = 0x2ca9f4c;
const hasWaypoint = 0x2ed713c;
const resetNearWaypoint = 0x2ed7150;
const skipWaypoint = 0x2ed7170;
const timeout = 0x2eeca4c;
const getDelay = 0x2eecbe8;
const prepareTimer = 0x2eecf0c;
const schedule = 0x2d041f0;
const manager = 0x2c9f760;
const javaBoolean = 0x3f561d4;

const first = Number(library.readBigUInt64LE(32));
const headers = Array.from({length: library.readUInt16LE(56)}, (_, i) => first + i * library.readUInt16LE(54));
const rx = headers.find(h => library.readUInt32LE(h) === 1 && library.readUInt32LE(h+4) === 5);
const start = Number(library.readBigUInt64LE(rx+32));
if (start !== 0x4376e00 || library.readBigUInt64LE(rx+40) !== BigInt(start) ||
        library.readUInt32LE(reroute) !== 0xa9be7bfd || library.readUInt32LE(timeout) !== 0xd100c3ff) {
    throw new Error('Unexpected ARM64 layout');
}
const branch = (pc, target, link = true) => {
    const delta = (target-pc)/4;
    if (!Number.isInteger(delta) || Math.abs(delta) >= 2**25) throw new Error('Branch out of range');
    return ((link ? 0x94000000 : 0x14000000) | (delta & 0x3ffffff)) >>> 0;
};
const address = (pc, target, reg) => {
    const delta = target-pc;
    return (0x10000000 | ((delta & 3) << 29) | (((delta >> 2) & 0x7ffff) << 5) | reg) >>> 0;
};
const renew = start + 12*4;
const connected = renew + 15*4;
const consume = connected + 10*4;
const names = consume + 10*4;
const status = Buffer.from('isMoto2ConnectedJNI\0');
const request = Buffer.from('consumeMoto2WaypointJNI\0');
const signature = Buffer.from('()Z\0');
const sig = names + status.length + request.length;
const end = sig + signature.length;
if (end > 0x4378000 || library.subarray(start, end).some(byte => byte !== 0)) {
    throw new Error('Unexpected segment padding');
}

function predicate(pc, name) {
    return [
        0xf81f0ffe, branch(pc+4, manager), // save LR, load NativeManager
        0xb40000c0, 0xaa1f03e1,           // null manager returns false, no ID cache
        address(pc+16, name, 2), address(pc+20, sig, 3),
        0xf84107fe, branch(pc+28, javaBoolean, false),
        0xf84107fe, 0xd65f03c0,
    ];
}
// Save all three JNI arguments and the original return address. A normal reroute
// must always resume at the original code, including its displaced first instruction.
const dispatch = [
    0xa9be07e0, 0xa9017be2,               // stp x0,x1,[sp,#-32]! ; stp x2,x30,[sp,#16]
    branch(start+8, hasWaypoint),
    0x360000a0,                           // tbz w0,#0,restore
    branch(start+16, consume),
    0x36000060,                           // tbz w0,#0,restore
    branch(start+24, resetNearWaypoint),
    branch(start+28, skipWaypoint),
    0xa9417be2, 0xa8c207e0,               // restore x2,x30 and x0,x1
    library.readUInt32LE(reroute),
    branch(start+44, reroute+4, false),
];
const timer = [
    0xf81f0ffe, branch(renew+4, connected),
    0x36000140,                           // tbz w0,#0,original timeout
    branch(renew+12, getDelay),
    0x7100001f, 0x529d4c08, 0x1a88c000,  // positive delay or 60000 ms
    branch(renew+28, prepareTimer),
    0x52801541,                           // power.cc timer site 0xaa
    branch(renew+36, schedule),
    0xf84107fe, 0xd65f03c0,
    0xf84107fe, library.readUInt32LE(timeout), branch(renew+56, timeout+4, false),
];
const code = [...dispatch, ...timer, ...predicate(connected, names), ...predicate(consume, names+status.length)];
if (start + code.length*4 !== names) throw new Error('Invalid native layout');
code.forEach((word, i) => library.writeUInt32LE(word, start+4*i));
Buffer.concat([status, request, signature]).copy(library, names);
library.writeUInt32LE(branch(reroute, start, false), reroute);
library.writeUInt32LE(branch(timeout, renew, false), timeout);
library.writeBigUInt64LE(BigInt(end), rx+32);
library.writeBigUInt64LE(BigInt(end), rx+40);
writeFileSync(path, library);
