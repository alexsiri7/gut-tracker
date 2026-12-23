# Suspects Specification

## Purpose
Show which foods and habits tend to come before bad days, honestly enough to act on.

## Requirements

### Requirement: Define a bad day
The app SHALL count a day as bad when any symptom is rated 2 or higher, and MUST leave days without a symptom rating out of all counts.

#### Scenario: Unrated day
- **WHEN** a day has food logged but no symptom rating
- **THEN** the day is counted neither as bad nor as good

### Requirement: Compare with and without
The app SHALL show, for each suspect, how many days were bad on the same or next day after it, alongside the same count for days without it.

#### Scenario: Suspect viewed
- **WHEN** onion preceded 5 bad days out of 7, and 5 of 21 days without onion were bad
- **THEN** both counts are shown together

### Requirement: Cover drinks
The app SHALL include coffee and water intake among the possible suspects.

#### Scenario: High-coffee days
- **WHEN** enough rated days have three or more coffees
- **THEN** those days are compared with the rest

### Requirement: Cover short sleep
The app SHALL include nights with under six hours asleep among the possible suspects, and MUST leave nights with unknown sleep out of that comparison.

#### Scenario: Short nights
- **WHEN** enough rated days follow nights of under six hours
- **THEN** those days are compared with days after longer nights

### Requirement: Admit thin evidence
The app MUST label a suspect as having too few days until there are at least five rated days with it and five without it, and MUST NOT describe any suspect as a proven cause.

#### Scenario: Two days only
- **WHEN** cream appears on only two rated days
- **THEN** it is labelled as having too few days
