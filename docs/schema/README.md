<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# docs/schema

kiko-models.xsd - XSD (format version 1) of the models exchange file written by `kiko-lite export-models`
(xml format) and served at GET /kiko/v1/models.xml. Described in ../MODELS.md.

Validate a file (needs libxml2): `xmllint --noout --schema kiko-models.xsd models.xml`
Green: "validates". Red: fix the exporter (gateway/kiko_lite/exchange.py) or the schema, not both blindly. Not run here.
