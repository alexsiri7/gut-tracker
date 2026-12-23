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
