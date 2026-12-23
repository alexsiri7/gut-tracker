# Drink Logging Specification

## Purpose
Count coffee and water with one tap.

## Requirements

### Requirement: One-tap coffee
The app SHALL record one coffee, with the current time, from a single tap on the Today screen.

#### Scenario: Coffee added
- **WHEN** the user taps to add a coffee
- **THEN** today's coffee count rises by one and the coffee appears in the log with its time

### Requirement: One-tap water
The app SHALL record one 250 ml glass of water, with the current time, from a single tap on the Today screen, and show the day's total in litres.

#### Scenario: Water added
- **WHEN** the user taps to add a glass of water
- **THEN** today's water total rises by 0.25 L

### Requirement: Undo a drink
The app SHALL let the user remove the latest coffee or water of the day with a single tap.

#### Scenario: Mistaken tap
- **WHEN** the user taps to remove a coffee
- **THEN** the latest coffee is removed and today's count falls by one

#### Scenario: Nothing to remove
- **WHEN** no coffee has been logged today and the user taps to remove one
- **THEN** the count stays at zero
