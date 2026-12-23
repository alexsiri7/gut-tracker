# Weekly Measures Specification

## Purpose
Track weight and waist once a week.

## Requirements

### Requirement: Weekly weight and waist
The app SHALL let the user record weight in kilograms and waist in centimetres once a week, starting from the previous values, and MUST allow either to be skipped.

#### Scenario: Both recorded
- **WHEN** the user adjusts both values and saves
- **THEN** both are stored for that week and the check-in stops showing as due

#### Scenario: Only weight recorded
- **WHEN** the user skips waist and saves
- **THEN** weight alone is stored for that week

### Requirement: Show when due
The app SHALL show the check-in as due on the Today screen when seven days have passed since the last one.

#### Scenario: A week has passed
- **WHEN** the last check-in was seven days ago
- **THEN** the Today screen shows it as due

### Requirement: Show recent trend
The app SHALL show recent weekly values for each measure, and MUST NOT set or suggest target values.

#### Scenario: Trend viewed
- **WHEN** the user opens the check-in with earlier weeks recorded
- **THEN** each measure shows its last six weekly values as a line

### Requirement: Flag marked weight loss
The app SHALL suggest contacting a GP if the loss was not intended when recorded weight falls by 5 percent or more within six months.

#### Scenario: Marked loss
- **WHEN** a saved weight is 5 percent below a weight recorded within the last six months
- **THEN** the suggestion is shown
