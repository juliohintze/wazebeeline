const { createHash } = require('node:crypto');
const { readFileSync, writeFileSync } = require('node:fs');

const path = process.argv[2];
const library = readFileSync(path);
const expectedHash = '19186be3764cd3e628a95579e5e7546cf5077ceff3dd3e2bdf366f603b257ec9';
if (createHash('sha256').update(library).digest('hex') !== expectedHash) {
    throw new Error('Waypoint patch requires the matching ARM64 libwaze.so');
}

const resumeNavigation = 0x2bf17c8;
const resetNearWaypoint = 0x2e2897c;
const skipWaypoint = 0x2e2899c;
const command = 0x4a01;

const headerOffset = Number(library.readBigUInt64LE(32));
const headerSize = library.readUInt16LE(54);
const headerCount = library.readUInt16LE(56);
const headers = Array.from({ length: headerCount }, (_, index) => headerOffset + index * headerSize);
const executable = headers.find(offset => library.readUInt32LE(offset) === 1
    && library.readUInt32LE(offset + 4) === 5);
const dispatcher = Number(library.readBigUInt64LE(executable + 32));
const remove = dispatcher + 20;
const branch = (from, to, opcode = 0x14000000) => opcode | (((to - from) / 4) & 0x03ffffff);

// The regular JNI entry runs its original prologue before continuing.
// The reserved command follows the reset and skip sequence used by native navigation.
const instructions = [
    0x52800009 | (command << 5),                  // mov w9, #command
    0x6b09005f,                                   // cmp w2, w9
    0x54000000 | (((remove - dispatcher - 8) / 4) << 5), // b.eq remove
    library.readUInt32LE(resumeNavigation),
    branch(dispatcher + 16, resumeNavigation + 4),
    0xf81f0ffe,                                   // str x30, [sp, #-16]!
    branch(remove + 4, resetNearWaypoint, 0x94000000) >>> 0,
    0xf84107fe,                                   // ldr x30, [sp], #16
    branch(remove + 12, skipWaypoint),
];

const renew = dispatcher + instructions.length * 4;
const backgroundTimeout = 0x2e3e3d8;
const getBackgroundDelay = 0x2e3e574;
const prepareBackgroundTimer = 0x2e3e898;
const scheduleTimer = 0x2c578f0;
const nativeManagerBridge = 0x2c115b8;
const callJavaBoolean = 0x3eb0864;
const checkConnection = renew + 15 * 4;
const connectionMethod = checkConnection + 10 * 4;
const connectionSignature = connectionMethod + 20;
const methodBytes = Buffer.from('isMoto2ConnectedJNI\0');
const signatureBytes = Buffer.from('()Z\0');
const adr = (from, to, register) => {
    const delta = to - from;
    return 0x10000000 | ((delta & 3) << 29) | (((delta >> 2) & 0x7ffff) << 5) | register;
};

// Reuse the native scheduler while the Moto II session or its reconnect service is active.
const timeoutPrologue = library.readUInt32LE(backgroundTimeout);
if (timeoutPrologue !== 0xd100c3ff) {
    throw new Error('Unexpected background timeout prologue');
}
const renewInstructions = [
    0xf81f0ffe,                                      // str x30, [sp, #-16]!
    branch(renew + 4, checkConnection, 0x94000000),
    0x36000140,                                      // tbz w0, #0, original timeout
    branch(renew + 12, getBackgroundDelay, 0x94000000),
    0x7100001f,                                      // cmp w0, #0
    0x529d4c08,                                      // mov w8, #60000 (fallback delay in ms)
    0x1a88c000,                                      // csel w0, w0, w8, gt
    branch(renew + 28, prepareBackgroundTimer, 0x94000000),
    0x52801541,                                      // mov w1, #0xaa (power.cc timer site)
    branch(renew + 36, scheduleTimer, 0x94000000),
    0xf84107fe,                                      // ldr x30, [sp], #16
    0xd65f03c0,                                      // ret
    0xf84107fe,                                      // original timeout: ldr x30, [sp], #16
    timeoutPrologue,
    branch(renew + 56, backgroundTimeout + 4),
];
const connectionInstructions = [
    0xf81f0ffe,                                      // str x30, [sp, #-16]!
    branch(checkConnection + 4, nativeManagerBridge, 0x94000000),
    0xb40000c0,                                      // cbz x0, return false
    0xaa1f03e1,                                      // mov x1, xzr (no method ID cache)
    adr(checkConnection + 16, connectionMethod, 2),
    adr(checkConnection + 20, connectionSignature, 3),
    0xf84107fe,                                      // ldr x30, [sp], #16
    branch(checkConnection + 28, callJavaBoolean),
    0xf84107fe,                                      // return false: ldr x30, [sp], #16
    0xd65f03c0,                                      // ret
];
const end = connectionSignature + signatureBytes.length;
if (library.subarray(dispatcher, end).some(byte => byte !== 0)
    || end > Math.ceil(dispatcher / 0x4000) * 0x4000) {
    throw new Error('Native patches do not fit the executable segment padding');
}
instructions.forEach((instruction, index) => library.writeUInt32LE(instruction, dispatcher + index * 4));
renewInstructions.forEach((instruction, index) => library.writeUInt32LE(instruction >>> 0, renew + index * 4));
connectionInstructions.forEach((instruction, index) => library.writeUInt32LE(instruction >>> 0, checkConnection + index * 4));
methodBytes.copy(library, connectionMethod);
signatureBytes.copy(library, connectionSignature);
library.writeUInt32LE(branch(resumeNavigation, dispatcher), resumeNavigation);
library.writeUInt32LE(branch(backgroundTimeout, renew), backgroundTimeout);
library.writeBigUInt64LE(BigInt(end), executable + 32);
library.writeBigUInt64LE(BigInt(end), executable + 40);
writeFileSync(path, library);
