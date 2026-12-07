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
const isNavigating = 0x2e08fe8;
const getBackgroundDelay = 0x2e3e574;
const prepareBackgroundTimer = 0x2e3e898;
const scheduleTimer = 0x2c578f0;

// Use the same route state and timer scheduler as the native position callback.
// On expiry, renew only while navigating with a positive configured delay.
const timeoutPrologue = library.readUInt32LE(backgroundTimeout);
if (timeoutPrologue !== 0xd100c3ff) {
    throw new Error('Unexpected background timeout prologue');
}
const renewInstructions = [
    0xf81f0ffe,                                      // str x30, [sp, #-16]!
    branch(renew + 4, isNavigating, 0x94000000),
    0x36000120,                                      // tbz w0, #0, original timeout
    branch(renew + 12, getBackgroundDelay, 0x94000000),
    0x7100001f,                                      // cmp w0, #0
    0x540000cd,                                      // b.le original timeout
    branch(renew + 24, prepareBackgroundTimer, 0x94000000),
    0x52801541,                                      // mov w1, #0xaa (power.cc timer site)
    branch(renew + 32, scheduleTimer, 0x94000000),
    0xf84107fe,                                      // ldr x30, [sp], #16
    0xd65f03c0,                                      // ret
    0xf84107fe,                                      // original timeout: ldr x30, [sp], #16
    timeoutPrologue,
    branch(renew + 52, backgroundTimeout + 4),
];
const end = renew + renewInstructions.length * 4;
if (library.subarray(dispatcher, end).some(byte => byte !== 0)
    || end > Math.ceil(dispatcher / 0x4000) * 0x4000) {
    throw new Error('Native patches do not fit the executable segment padding');
}
instructions.forEach((instruction, index) => library.writeUInt32LE(instruction, dispatcher + index * 4));
renewInstructions.forEach((instruction, index) => library.writeUInt32LE(instruction >>> 0, renew + index * 4));
library.writeUInt32LE(branch(resumeNavigation, dispatcher), resumeNavigation);
library.writeUInt32LE(branch(backgroundTimeout, renew), backgroundTimeout);
library.writeBigUInt64LE(BigInt(end), executable + 32);
library.writeBigUInt64LE(BigInt(end), executable + 40);
writeFileSync(path, library);
