# Changelog

## [0.2.0](https://github.com/bhklab/adverse-event-portal-data-processing/compare/v0.1.0...v0.2.0) (2026-12-11)


### Features

* added script to utilize Anthropic API to enrich dailymed annotations by providing timelines on adverse events where possible ([30822db](https://github.com/bhklab/adverse-event-portal-data-processing/commit/30822db6b4f71618cb6022c5ecf009c72bb2370d))
* appending to git ignore and added environment dependencies ([193275d](https://github.com/bhklab/adverse-event-portal-data-processing/commit/193275d0b7bad8f55a2adc9d92a575b49736cbfb))
* built utility class to share functions logger initialization and API key reading from local across scripts ([6fe8336](https://github.com/bhklab/adverse-event-portal-data-processing/commit/6fe833695ba10cf9b542f586f960d7e120e5b1b7))
* created file for adding ctcae medra mappings to enrich dailymed adverse events ([9160f28](https://github.com/bhklab/adverse-event-portal-data-processing/commit/9160f2878c27ede6c9efebf692f5f1e168fc758f))
* created file for pulling ctcae annotations ([e8293ac](https://github.com/bhklab/adverse-event-portal-data-processing/commit/e8293ac607722efb990f59716215df7dffb73831))
* created script for fetching annotationdb annotations ([f08bff7](https://github.com/bhklab/adverse-event-portal-data-processing/commit/f08bff7fb40d315d1abf73b34ca86979b58901f9))
* created Snakefile rules and built dependencies ([d0be92f](https://github.com/bhklab/adverse-event-portal-data-processing/commit/d0be92f2472d998d20a39f5e82426d3d702d06f6))
* small documentation update ([b5ce3ac](https://github.com/bhklab/adverse-event-portal-data-processing/commit/b5ce3ac78994fc50d0c96ae63f3101589350c850))


### Bug Fixes

* udpated pixi version to hopefully fix building issue on GH ([31f47db](https://github.com/bhklab/adverse-event-portal-data-processing/commit/31f47dbf13c08de70dda09f0cea46d7b2367ad7e))
