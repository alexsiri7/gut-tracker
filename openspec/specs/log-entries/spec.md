# Log Entries Specification

## Purpose
Keep what every kind of log entry has in common: the day it belongs to, and knowing whether it was saved.

## Requirements

### Requirement: Day of an entry
The app SHALL record each meal, drink, gut check and weekly check-in with its time and the phone's UTC offset at that time, and MUST assign it to the calendar day these two give. The day MUST stay the same when the user later changes time zone, unless the user changes the entry's time.

#### Scenario: Late evening entry
- **WHEN** the user logs a drink at 23:30 on the phone's clock, when it is already the next day in UTC
- **THEN** it belongs to the day the phone showed

#### Scenario: Meal edited after travelling
- **WHEN** the user corrects the foods of an earlier meal in another time zone and leaves its time as it is
- **THEN** the meal stays on the same day

### Requirement: Report unconfirmed saves
When the server does not confirm a change to the log while the screen where the user made it is still shown, the app SHALL tell the user there, unless the server refused the session, which returns to sign-in. For the form of a meal, gut check or weekly check-in it SHALL also do so if the user has left the form, as long as the app stays open and signed in. Saving the same meal again from its form MUST NOT log it twice.

#### Scenario: Save not confirmed
- **WHEN** the server does not confirm a save, without refusing the session, while its form is still shown
- **THEN** the form says so and keeps what the user entered

#### Scenario: Form already left
- **WHEN** the server does not confirm a form save, without refusing the session, after the user has gone to another screen
- **THEN** that screen says so and asks the user to check the log

#### Scenario: Meal saved again
- **WHEN** a meal was stored but the confirmation got lost, and the user taps Save again
- **THEN** the log has the meal once
