# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-24

### Added
- Plugin skeleton and a marketplace manifest, so the plugin can be installed with
  `/plugin install toolkit@robertgontarski`.
- `/toolkit:php`, a skill with rules for writing PHP. Claude loads it on its own when it works on PHP
  code, and reads the parts about class design, databases, Doctrine, Symfony, tests and other topics only
  when the task needs them.
- `/toolkit:develop`, a skill that takes a code change from start to finish: it detects the stack, plans,
  implements, verifies and summarises. Claude may propose it for a larger change, but it runs only when you
  call it or agree, and does not commit unless you ask.
- `toolkit:developer`, an agent that `/toolkit:develop` uses for large, independent parts in several languages
  and for long, repetitive work such as the same change in many files.

[Unreleased]: https://github.com/robertgontarski/toolkit/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/robertgontarski/toolkit/releases/tag/v0.1.0
