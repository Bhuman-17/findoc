"""Deduplicate source references for model delivery, preserving the full stored ledger.

This projection never participates in financial arithmetic or verification. Values,
definitions, warnings and source pointers stay available to the model; repeated
publisher/PDF metadata is sent once instead of once per derived ratio input.
"""
from copy import deepcopy
import hashlib
import json


def project_model_context(data: dict) -> dict:
    references = {}
    fields = {'symbol','documentId','document_id','file','filename','chunk_id','page',
              'printed_page','url','source','source_type','sha256','as_of','unit','scope','period'}

    def walk(value):
        if isinstance(value, list):
            return [walk(v) for v in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, val in value.items():
            if key == 'evidence' and isinstance(val, list):
                pointers = []
                for item in val:
                    if not isinstance(item, dict):
                        pointers.append(deepcopy(item))
                        continue
                    reference = {k:v for k,v in item.items() if k in fields}
                    # Unknown evidence shapes remain intact rather than vanish.
                    if not reference:
                        pointers.append(deepcopy(item))
                        continue
                    uid = hashlib.sha256(json.dumps(reference, sort_keys=True, default=str).encode()).hexdigest()
                    references[uid] = reference
                    pointer = {'source_reference_id': uid}
                    if pointer not in pointers:
                        pointers.append(pointer)
                result[key] = pointers
            elif key == 'companies' and isinstance(val,list) and any(isinstance(c,dict) and 'records' in c for c in val):
                result[key] = [walk({k:v for k,v in c.items() if k!='records'}) for c in val]
                result['company_records_location'] = 'The same company statement cells are in the top-level records ledger.'
            else:
                result[key] = walk(val)
        return result

    result = walk(data)
    if references:
        result['source_reference_catalog'] = references
        result['source_reference_note'] = ('Resolve evidence source_reference_id against this catalog. '
            'Complete original source rows and formula inputs remain in the persisted governed ledger; '
            'this delivery projection does not establish that an omitted source field is absent from a filing.')
    return result
