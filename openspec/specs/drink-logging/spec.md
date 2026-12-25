# Drink Logging Specification

## Purpose
Count coffee and water, from one tap or from a photo.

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

### Requirement: Count photographed drinks
The app SHALL count each coffee or glass of water in a photo-logged entry in that day's totals and in suspects, the same as a tap: one coffee, or 250 ml of water. Removing the drink from the entry, or undoing it, MUST remove it from the totals.

#### Scenario: Coffee photographed
- **WHEN** an entry's photo is recognised as a cup of coffee
- **THEN** the coffee count for the day the coffee was had rises by one

### Requirement: Undo a drink
The app SHALL let the user remove the latest coffee or water of the day with a single tap.

#### Scenario: Mistaken tap
- **WHEN** the user taps to remove a coffee
- **THEN** the latest coffee is removed and today's count falls by one

#### Scenario: Nothing to remove
- **WHEN** no coffee has been logged today and the user taps to remove one
- **THEN** the count stays at zero
