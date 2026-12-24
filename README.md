# gut-tracker
A private phone web app for logging food, drinks, gut symptoms and weekly measurements in seconds, to find likely IBS triggers.

## Android app

`android/` is a placeholder app (`net.interstellarai.guttracker`) so that the phone already
gets gut-tracker from Play internal testing. #15 replaces it with the web app wrapper, keeping
the package name, the upload key (Doppler `shared`/`stg_gut_tracker`, alias `gut-tracker`) and
the version code (commit count of main), so installed copies update in place.
