# Ansys medini analyze SRAC adapter

Convert a local ReqIF XML export of safety goals and requirements into a JSON evidence file. The adapter reads the source and mapping, performs no network calls, and writes only a new output file. Python 3.10+ is required and the runtime uses the standard library.

## Try the synthetic fixture

Run these commands from `adapters/ansys-medini`.

```sh
python -m pip install .
srac-medini --input examples/synthetic.reqif --mapping mapping.example.json --source-kind synthetic --output demo-evidence.json
python -m unittest discover -s tests -v
```

The example was authored for testing and identifies itself as synthetic. It includes a safety goal with an enumeration value, a linked requirement with a Boolean value of `false`, and an absent review value.

## Use an approved medini export

In the medini model browser, select the safety goals or requirements model and choose **Export > Goals/Requirements to ReqIF/RIF**. Select ReqIF and save the plain `.reqif` file. Ansys documents which properties and relations are included. [Ansys requirements exchange guide](https://ansyshelp.ansys.com/public/Views/Secured/medini/v261/en/medini_analyze_ug/export_and_import_of_requirements.html)

Set the mapping keys to the exported `SPEC-OBJECT-TYPE` identifiers. For each type, use the `safety-goal` or `safety-requirement` role and map any of `safetyRelevance`, `safetyClass`, `decisionStatus`, `rationale`, and `componentId` to that type’s attribute-definition IDs. Use `{"objectTypes": {}}` to inspect source type IDs and attributes before creating a mapping. Select `--source-kind medini-export` for a file you exported from medini.

The output preserves item and relationship IDs, direction, names, last-change times, and explicit attributes. Mapped fields without an exported value are `unknown`. Other types are retained as `unmapped`. Enumeration values include their IDs and labels. Targets absent from the file are reported by ID. The source and mapping SHA-256 digests cover the original file bytes. The extraction timestamp is recorded separately from the source timestamps.

The format is an adapter-local JSON contract. The adapter converts the objects and relations present in the file. Specification hierarchy, hazard analyses, FMEAs, fault trees, and electronic signatures are outside this version’s scope. Validation against an actual medini export and an external SRAC consumer is pending.
