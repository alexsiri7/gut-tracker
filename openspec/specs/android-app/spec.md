# Android App Specification

## Purpose
Let the author install gut-tracker on their Android phone from Google Play.

## Requirements

### Requirement: Installable from Play
The system SHALL provide an Android app, with the package name net.interstellarai.guttracker, that is released to the Google Play internal testing track.

#### Scenario: Tester installs the app
- **WHEN** a listed internal tester installs the app from Google Play
- **THEN** it opens from the phone's app drawer with the gut-tracker name and icon

### Requirement: Same app as the web
The Android app SHALL show the web app full screen, so that a change to the web app reaches it without a new release.

#### Scenario: Signing in
- **WHEN** the user signs in from the Android app
- **THEN** sign-in completes and shows the same data as in the browser

### Requirement: Offer Play updates
The Android app SHALL ask Google Play for a newer version before it opens the web app, and offer it if there is one. When an update has been downloaded, the next opening SHALL ask to restart. The app MUST open the web app if the user declines or if Play does not answer within 2 seconds. It MAY leave out a question it has already asked until the app is started afresh.

#### Scenario: Update offered
- **WHEN** Google Play has a newer version and the user opens the app
- **THEN** the update is offered before the web app opens, and the web app opens after the user answers

#### Scenario: Update downloaded
- **WHEN** an update has been downloaded and the user opens the app again
- **THEN** the app asks to restart, and opens the web app if the user chooses to do so later

#### Scenario: Play does not answer
- **WHEN** Google Play has not answered within 2 seconds
- **THEN** the web app opens

### Requirement: Web app on Chromebooks
On a Chromebook, the Android app SHALL have ChromeOS install and open the web app itself.

#### Scenario: Opened on a Chromebook
- **WHEN** the user installs the app from Google Play on a Chromebook and opens it
- **THEN** ChromeOS opens the installed web app
