# cybersnip apps

Two native apps with the same screens: iOS in SwiftUI ([Cybersnip](Cybersnip)) and Android in Kotlin with Jetpack
Compose ([android](android)). They talk to the [cybersnip server](../server).

| iOS | Android | Settings |
|---|---|---|
| <img src="screenshots/ios.png" width="260" alt="iOS app"> | <img src="screenshots/android.png" width="260" alt="Android app"> | <img src="screenshots/android-settings.png" width="260" alt="Settings: the cybersnips of a group, each with its own switch, DevEUI, battery voltage, last contact and firmware version"> |

## How they work

- **Access:** Settings → *Import certificate…*, choose the `.p12` file issued in the dashboard and enter its password.
  The certificate names the server and identifies the phone; there is no server address field, no user name and no
  password. iOS keeps the file in the keychain, Android in the private storage of the app with the password encrypted
  by a key in the Android Keystore.
- **Control:** up to three levels, swiped sideways. Each has a main switch for all of its cybersnips and eight
  positions for groups. Positions without a group are greyed out.
- **Switching:** hold the lip of a protective cover for 1 second to lift it, then hold the button for 3 seconds.
  Letting go earlier sends nothing. The sign of a switch shows LINK in green while connected and CUT in red once disconnected.
- **Single cybersnips:** in Settings a tap on the number of devices of a group lists them with DevEUI,
  battery voltage, last contact and firmware version. Each has the same guarded switch and can be switched alone.
- **Firmware update:** the installed firmware stands beside the battery voltage (FW n); a newer version on offer is shown in a line below. With an admin
  certificate a tap starts the update over LoRaWAN; the progress is shown and the update can be aborted.
  Other certificates only see the state.
- The state is read from the server every 5 seconds while the app is in front.

## Building

The wordmark typeface Neuropol is a third-party font and is not part of the repository. Put `neuropol.otf` into
`Cybersnip/Fonts/` and `android/app/src/main/res/font/` before building.

**iOS** (Xcode 16 or newer, iOS 17):

    xcodebuild -project Cybersnip.xcodeproj -scheme Cybersnip -destination 'generic/platform=iOS Simulator' build

For a device, add `DEVELOPMENT_TEAM=<your team id> -allowProvisioningUpdates`.

**Android** (JDK 17, Android SDK 35):

    cd android
    ./gradlew assembleGithubDebug

There are two variants: `github` updates itself from the releases of this project (card "Update" on the
info page, asked only on a tap; Android accepts a release only if it is signed with the key of the installed app), `fdroid`
holds no such code and is meant for stores (`./gradlew assembleFdroidRelease`).

## State

Both apps have been run in the simulator and the emulator against a server with simulated demo devices: importing a
certificate, reading the levels, disconnecting and reconnecting a group. The Android app has also been
tried on a real phone, the iOS app has not. The path to a real cybersnip over LoRaWAN is untested.

The **Log** tab of both apps lists the last commands and changes of the setup from the server (`GET /log`),
newest first, and loads older entries on request.

The icons of the Android tab bar and the scissors are outlines from the Feather icon set (MIT License).
