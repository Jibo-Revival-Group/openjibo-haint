# OpenJibo

This Home Assistant integration connects your Jibo to Home Assistant. With it, Jibo can:
- Control lights, thermostats, switches, fans, covers (blinds, shades, curtains), scenes and scripts by voice
- Pass anything else Home Assistant's Assist understands (locks, media players, sensors, to-do lists, your own sentences)
- Act as a speaker: play audio, text-to-speech and announcements from Home Assistant
- Show his camera, battery, temperatures, charging state and more as Home Assistant entities
- Speak any text with the **Speak** action (`jibo.say`) or his **Speak** notify entity (`notify.send_message`)

## Requirements
- Jibo robot
- Home Assistant 2026.5.2 or newer, with HACS installed
- For 5x1, OpenJibo.com, or a self-hosted server: internet (or a reachable server)
- For 5x1 and Self-Host BEefy: Home Assistant and the Jibo on the same network

## Installation
1. In HACS, open the menu › **Custom repositories**, add `https://github.com/Jibo-Revival-Group/openjibo-haint` as an **Integration**.
2. Find **OpenJibo** in HACS, download it, and restart Home Assistant.

To update, open OpenJibo in HACS when it shows an update, download it, and restart Home Assistant.

## Setup
1. Go to Devices and click Add Integration
2. Search for OpenJibo
3. Choose **Which Server is Used?**

Jibos on the same network show up on their own (1.3.0.0): Home Assistant shows **Discovered: <robot name>** under Devices. Click **Add**, choose the server, and the robot's IP is already filled in. Discovery needs BEacon on the robot.

### 5x1
Uses BEefy at `api.5x1.com`. Enter the Jibo's IP address. The robot shows that Home Assistant machine's IP and asks Yes or No. On Yes it saves a shared password and points its conversation server at `api.5x1.com`. After that, BEefy tells the robot what to send when you say things like "turn on the lights," and the robot calls Home Assistant. If the Jibo's IP changes, it tells Home Assistant the new address and proves it with the password.

### Self-Host BEefy
Same pairing as 5x1, but the robot keeps whatever conversation server it already uses. Point the robot at your BEefy server before setup.

### OpenJibo.com
Uses `https://api.openjibo.com`. Enter a name and, if you want, the robot's IP (for the online sensor and `jibo.say`). A pairing code appears as a Home Assistant notification. Sign in at the OpenJibo portal with the code your Jibo speaks, then paste the notification code into the portal.

### Self-Host OpenJibo
Same as OpenJibo.com, except you enter your own server URL (for example `http://192.168.1.10:24605`). Finish pairing in that server's portal (`<SERVER_URL>/portal`).

### Phoenix
Not supported.

## Rooms and Areas
Put the Jibo device in a Home Assistant Area (Settings › Devices › Jibo › Area). Then "turn on the lights" and other commands that don't name a room act on Jibo's Area. Light and other entities inherit their device's Area unless they have their own Area assigned.

Naming a room works from anywhere: "turn on the bedroom lights", "turn off all office lights" and "turn on both kitchen lights" act on that Area. If no Area has that name, the words are matched against device names instead, so "turn on hexagonal lights" finds a light called Hexagonal Lights (1.4.1.0).

## Troubleshooting

**Jibo says "Assign me to an Area in Home Assistant so I can control this room."**
- Check the Jibo device has an Area (see above).
- Check there is only one Jibo device for this robot under Settings › Devices. Re-pairing after Jibo's IP address changed can leave an old OpenJibo entry behind; the Area may be set on the old device while the robot now uses the new one. Delete the old entry and set the Area on the remaining device.
- On integration 1.4.0.0 and older, naming a room that doesn't exist (or a device name Jibo took for a room) also gave this message. Update to 1.4.1.0 or newer.
- With debug logging on, the integration logs why no Area was found: no device for this entry, or the device that has no Area.

**A light command does nothing or reports a failure**
Jibo waits up to three seconds for a light-command result. A successful reply confirms that Home Assistant completed the service call; it does not verify the physical light's state. BEefy and 5x1 always return commands through the requesting robot, which authenticates to Home Assistant using its saved Yes/No pairing. They do not use portal pairing codes or the legacy Home Assistant WebSocket connection. Portal pairing remains available only for older servers such as OpenJibo.com.

Enable debug logging for OpenJibo and repeat the command. Match the `requestId` in the integration's command receipt, target Area, and result logs with the server's dispatch and result logs. Missing Areas, empty rooms, authentication failures, and service errors return failures. A timeout means confirmation did not arrive; the action may still have executed, so check the light before repeating it.

After updating, restart the integration and server, then test one room-light command and one named-light command. Each should produce one service call and one correlated result. If Jibo requests pairing, use the pairing flow for your selected server above.

For other problems, ask on the [Jibo Revival Group forum](https://forum.jiborevival.com).

## Jibo telemetry

**IP Address** shows Jibo’s current configured address for all pairing modes,
including robot IP updates, refreshed every 30 seconds. Without a configured
address, the sensor shows unknown. The retired **Head Touch** entity is removed
automatically when the integration reloads. If you entered his IP, an entity
also shows whether he is online.

**Charging State** reports Charging, Not Charging, or Not Plugged In.
**Microphone RMS** reports the SDK's raw `db_rms` waveform level in dB; it is
not calibrated environmental sound-pressure level (dB SPL). Audio uses a separate
one-second refresh, while the other readings refresh every 30 seconds.
**Sleeping** uses the same one-second refresh and reports on during nighttime
sleep or a daytime nap, and off when awake or running another skill. An
uninitialized sleep state or lost connection makes it unavailable.
The **Go to Sleep** button invokes Jibo's normal sleep behavior. Privacy mode,
active camera streaming, or an uninterruptible skill can refuse the command.

The **Speak** action (`jibo.say`) includes a picker for one or multiple Jibo
devices. Leave Robots empty to speak on all configured robots. Existing YAML
using a robot name in `robot` still works.

Native BE/BEacon pairing adds a **Battery** percentage sensor to the existing
Jibo device, alongside **Plugged in**, **Battery Temp**, **Main board Temp**,
**CPU Temp**, **System Voltage**, **Fan Speed**, **Speaker Volume**, and
**Hatch State**. Temperatures use °C, voltage uses V, and fan speed and speaker
volume use percentages. Hatch State shows open/closed; Plugged in shows power
connection status. All readings share one refresh every 30 seconds using the pairing credentials and
follows robot IP updates. Missing readings or connection failures mark the
sensor unavailable. Update BEam as well as this integration to enable it.

The **Speak** notify entity (`notify.<jibo name>_speak`) makes Jibo say a message
with `notify.send_message`, in his own voice. Like `jibo.say`, it reports an error
when he can't be reached or while his camera is streaming.

To report a problem, download the diagnostics from the device page. The pairing
password, addresses and the robot's name are left out.

## Touch, people, screen, settings and photos

Native BE/BEacon pairing also adds:

- **Head Touch**, an event entity with `touched` and `released`, for automations. Jibo pushes it, so it arrives at once.
- **Someone in View** and **People in View**: how many people Jibo's own vision is tracking, held for five seconds
  while a face is lost. No pictures and no names reach Home Assistant.
- **Screen**, a camera entity that shows what is on Jibo's face. It is his display, not his camera.
- **Captions**, **Automatic Updates** and **Wake-up Time** (2:00 to 11:00).
- **Photos** Jibo took, in the Media panel under **Jibo**. Everybody who can sign in to this Home Assistant can see them.

Touch and vision come from the robot's own services on ports 8282 and 8484. The screen, settings and photos need
BEacon without a password: with one set, they are unavailable and everything else keeps working.

## Jibo as a speaker (1.4.0.0)

Native BE/BEacon pairing adds a **media player** for each Jibo (`media_player.<jibo name>`). It needs BEam with the
Home Assistant speaker (beta, December 2026 or newer); older robots leave it unavailable.

- `media_player.play_media` plays an http(s) URL or a Home Assistant media source (Media panel, local media,
  TTS). Jibo opens his Music player showing "Now playing from Home Assistant" with the title, like AirPlay.
- `tts.speak` (or `play_media` with `announce: true`) is an announcement: Jibo pauses what Home Assistant is
  playing and turns his own music down, plays it without changing the screen, then carries on.
- Play, pause, stop, volume (Jibo's 0-10 volume), volume up/down and mute (mutes only what Home Assistant plays).
- "Hey Jibo" turns Home Assistant's audio down while he listens and answers. Swiping the player down stops it.
- Formats: MP3, WAV, OGG/Vorbis and AAC in an MP4/M4A file. Raw `.aac` (ADTS) files don't play.
- Jibo fetches the URL himself, so Home Assistant's internal URL must be reachable from him. An `https` URL with a
  Let's Encrypt certificate fails on Jibo; use Home Assistant's local `http://` address as its internal URL.

## Jibo camera streaming

Native BE/BEacon pairing provides a Camera entity and **Start Camera Stream**,
**Stop Camera Stream**, and **Toggle Camera Stream** buttons on the existing
Jibo device. HA must reach Jibo locally on port 8123 and have its ffmpeg
integration available. Viewing the Camera does not start capture. While someone
is watching, Jibo's light ring pulses green. `camera.turn_on` and `camera.turn_off`
start and stop the stream as well, for automations and scripts.

Measured on one real Jibo over Wi-Fi: 1280×720 at about 15 frames per second. Cloud-only
OpenJibo pairings do not expose these local camera entities.

## Everyday voice controls (5x1 / self-hosted BEefy)

Integration **1.1.0.0** adds `entity_control` support. Install this integration,
then a BEam native relay or BEnch relay build that forwards `domain`, `scope`,
`value`, and `unit`, then the BEefy build containing
`HomeAssistantEntityCommandParser`. Restart/reload each updated component.
All three components are required; an older relay drops new action parameters.
Existing pairing and legacy commands remain supported. This expansion does not
add new server capabilities to OpenJibo.com or self-hosted legacy OpenJibo.

| Device | Example commands |
| --- | --- |
| Lights | “Set the bedroom lights blue”; “Set the lights to 40 percent”; “Set the desk lamp to warm white”; “Set the lights to 3000 Kelvin”; “Turn off all office lights” |
| Thermostats | “Set the bedroom thermostat to 72”; “Set the thermostat to 20 Celsius”; “Set the thermostat to heat”; “Turn off the thermostat” |
| Switches | “Turn on the desk switch”; “Turn off the switches in the bedroom” |
| Fans | “Turn on the fan”; “Set the office fan to 50 percent” |
| Covers / blinds / shades / curtains | “Open the bedroom blinds”; “Stop the curtains”; “Set the blinds to 25 percent” |
| Scenes | “Activate scene movie time” |
| Scripts | “Run the bedtime script” |

Light colors: red, green, blue, yellow, orange, purple, pink, white, cyan, and
magenta. White temperature accepts warm white, cool white, or Kelvin. Warm/cool
white use 2700/6500 K within the device's supported range. Thermostat modes are
heat, cool, heat cool, auto, off, dry, and fan only, where supported by the entity.
Existing warmer/cooler requests and indoor temperature queries continue to work.
Explicit Celsius/Fahrenheit requests convert to HA's configured temperature unit;
requests without a unit retain existing HA temperature behavior.

Unnamed commands use Jibo's Area, and named rooms work as described under
[Rooms and Areas](#rooms-and-areas). Named single devices use entity names/aliases
first, then an Area of that name. Multiple single-device matches prompt for a
choice; answer with a unique displayed name or entity ID, or say “cancel.” Pending
choices expire after 60 seconds. Scenes and scripts require their entity names.
Whole-home requests require explicit wording, such as “turn off all lights.”

Capabilities and values are checked before group actions run. An unavailable or
unsupported group member rejects the request. Percentages must be between 0 and
100; cover position 0 is closed and 100 is open. A service failure during execution
can leave part of a group changed. Jibo confirms HA service completion, rather
than physical device state or completion of a running script. Timeouts are not
retried automatically because the action may already have run.

### Anything else Assist understands (1.2.0.0)

When Jibo hears something none of his own commands handle, he asks Home Assistant's built-in Assist (Settings › Voice assistants) before falling back to his usual answers. That brings everything Assist understands to Jibo, for example:
- Locks: “Is the front door locked?”, “Lock the front door”
- Media players: “Pause the living room”, “Set the TV volume to 20”
- States and sensors: “Is the garage door open?”, “What's the humidity in the bedroom?”
- To-do lists: “Add milk to my shopping list”
- Your own custom sentences and intent scripts

Jibo only speaks Assist's answers and confirmations. If Assist doesn't understand the sentence or reports an error, Jibo carries on as if it hadn't asked. It always uses Home Assistant's built-in agent, even if you've set an AI agent as your default. Assist only controls entities exposed to it (Settings › Voice assistants › Expose); locks and alarms are not exposed by default, so expose them only if you're comfortable with anyone near Jibo using them. Needs this integration, BEam or BEnch beta with the relay update, and BEefy from November 2026.

## Development

Run the mocked receiver and reconnect tests from this repository with:

```sh
python3 -m unittest discover -s tests -v
```

### Real-device smoke checklist

After upgrading all components, use a test Area and confirm HA's service traces
and the resulting device behavior:

1. Light: on/off, brightness 0/50/100, blue, warm/cool white, and an in-range Kelvin
   value; try color on an on/off-only light and verify rejection.
2. Thermostat: existing setpoint/query/warmer/cooler commands, supported heat/cool/off
   modes, and an explicit temperature in the opposite unit; reject an unsupported mode.
3. Switch: named on/off and a room command; verify another Area stays unchanged.
4. Fan: on/off and 0/50/100 percent; reject speed on a fan without speed support.
5. Cover: open, close, stop, and 25 percent; reject position on an unsupported cover.
6. Scene/script: activate by name and check a missing name causes no action.
7. Assign duplicate aliases, request a single device, and verify no call occurs
   before clarification. Choose one, repeat with cancellation, and test expiry.
8. Test inherited and overridden Areas, mixed-capability groups, an unavailable
   device, disconnected HA, and missing pairing. Correlate each request/result ID;
   verify one dispatch per request and no automatic retry after a timeout.
