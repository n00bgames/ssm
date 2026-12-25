# SSM for Android

This client runs the mobile SSM interface in Android System WebView. Use a phone with Android 8.0 (API 26) or newer, an up-to-date WebView and access to the configured HTTPS server. The app requests Internet access only. Sign in to your SSM account or choose **Sign Me Up!**. The app and browser have separate sign-in sessions.

Android Back closes a dialog or follows the current page history. Use the system picker to select one or several files for uploads. Save exports using Android’s **Save as** dialog. Keep the page open until saving finishes. Choose a private destination for account data and database backups. External web links open in a browser. If SSM is offline, reconnect and tap **Try again**.

## Build for a server

Install JDK 17 and the Android SDK with platform 35 and Build Tools 34.0.0. Set `ANDROID_HOME` or specify `sdk.dir` in an untracked `android/local.properties`. Run these commands in `android/` from a full checkout. Use `gradlew.bat` on Windows.

```sh
./gradlew -PssmOrigin=https://ssm.example.org testDebugUnitTest lintRelease assembleDebug
./gradlew -PssmOrigin=https://ssm.example.org assembleRelease
```

Replace the example with the server’s HTTPS origin without a path, port or trailing slash. The origin is visible in the APK. Never add accounts, passwords, keys or tokens. For Android Studio, set `ssmOrigin` in your user Gradle properties. The version comes from the repository’s `VERSION` file. The debug variant has its own application ID and data.

The debug package is in `app/build/outputs/apk/debug/`. The release build in `app/build/outputs/apk/release/` is unsigned. Use Android Studio’s **Generate Signed Bundle / APK** or the SDK’s `apksigner` with your own private keystore. Verify the signed APK before distribution. Keep an encrypted backup of the signing key outside the checkout. Updates require the same signing key and application ID. Choose a distinct application ID for independent distributions.

## Checks before distribution

- Verify the target site, launcher icon, registration, login and sign-out on an emulator and a physical phone.
- Check both phone orientations and open the demo. Test the Android Back gesture, external links and offline retry.
- Use synthetic data to test a multi-image upload, ZIP selection, CSV download and Seedling JSON export. Confirm saved files reopen correctly.
- Keep signing files, generated packages, local SDK paths and private server configuration out of Git.
