# Comment conventions per language

A comment earns its lines only when it carries something a competent reader cannot get from
the code: a business rule, a gotcha, a cross-layer contract, a hazard, the domain meaning of
a value. Aim for 1-3 lines. Present tense. No tickets, no change history.

Match the style already used in the file or project before introducing another. Before
adding tags, look for lint rules that make tags mandatory; if one applies, tag completely or
use a plain comment. A half-tagged doc block breaks lint and builds.

## Java
- Javadoc `/** ... */` directly above the declaration, before annotations.
- First sentence is the summary and ends with a period. Add `@param`, `@return`, `@throws`
  only when they say something the signature does not, unless Checkstyle `JavadocMethod` or
  `-Xdoclint` requires them (then all of them).
- Use `{@code ...}` for code, `{@link ...}` for references. No HTML that fails doclint.
- Do not comment `@Override` methods unless behavior differs from the contract.

## JavaScript (Node.js)
- JSDoc `/** ... */` directly above the function, with `@param {Type} name` and `@returns`
  only when types or meaning are not clear from the signature.
- If ESLint has `valid-jsdoc` or `jsdoc/require-*` rules: tag completely (every `@param`,
  `@returns` where a value is returned) or use a plain `//` comment.
- CommonJS and ES modules alike; do not document `module.exports` lines.

## TypeScript
- TSDoc `/** ... */`. Do not repeat types in tags (the signature has them): `@param name - text`,
  `@returns text`, `@throws text`. `@remarks` for a longer note, `@deprecated` with a reason.
- Same lint caveat as JavaScript (`jsdoc/*`, `tsdoc/syntax`).

## Go
- godoc: a `//` block directly above the declaration, zero blank lines between.
- The first word is the identifier's name: `// Parse reads ...`. Full sentences.
- Document exported identifiers; comment unexported ones only when non-obvious.
- Package comment (`// Package x ...`) lives in exactly one file, normally `doc.go`.
- `// Deprecated:` as its own paragraph for deprecations.

## Python
- Docstring `"""..."""` as the first statement of the function, class or module (PEP 257):
  one-line summary, blank line, optional detail.
- Follow the project's section style (Google `Args:`/`Returns:`, NumPy, or Sphinx). Add
  sections only when a parameter's meaning is not obvious from its name and annotation.
- Use `#` comments inside bodies for a single non-obvious step, not as a function header.

## Ruby
- RDoc: a `#` block directly above `def`, no blank line between.
- Do not add `@param`/`@return` unless the file already uses YARD tags; then match YARD.
- `# :nodoc:` stays untouched. Rubocop `Style/Documentation` applies to classes and modules
  only when enabled.

## Other languages
The guard cannot verify them (it reports UNVERIFIED). Use the language's official
doc-comment convention (KDoc, XML doc, rustdoc, PHPDoc, ...), keep the same compactness
rules, and tell the user those files were not machine-checked.
