"""Two frozen prompts; both use the original input allowlist and output parser."""
from evidence_core import INSTRUCTION, make_messages, token_ids

RELATION_RULES = (
    "Before selecting evidence, silently identify exactly what is requested and check its subject, "
    "relation, object, and stated restrictions. An entity mentioned in the right article but bound "
    "to a different role, place, time, or group cannot answer the question. A why-question needs a "
    "reason; a numerical question needs the requested quantity and denominator. A first/largest "
    "claim needs matching comparison scope. Copy enough of the sentence to keep the relation and "
    "its restrictions visible. When an explicit matching relation exists, extract that answer "
    "despite nearby distractors; otherwise use insufficient. Do not print these checks."
)

def messages_for(row, variant):
    messages = make_messages(row)
    if variant == 'original':
        return messages
    if variant != 'relation':
        raise ValueError('Unknown prompt variant: ' + str(variant))
    prefix = INSTRUCTION + '\n\n'
    content = messages[0]['content']
    if not content.startswith(prefix):
        raise ValueError('Frozen original prompt changed')
    return [{'role': 'user', 'content': INSTRUCTION + ' ' + RELATION_RULES + '\n\n' + content[len(prefix):]}]

def checked_ids(tokenizer, row, cfg, variant):
    ids = token_ids(tokenizer, messages_for(row, variant), True)
    if len(ids) > cfg['max_prompt_tokens'] or len(ids) + cfg['max_new_tokens'] > cfg['max_sequence_length']:
        raise ValueError('Full prompt exceeds frozen budget; no truncation: ' + row['key'])
    return ids
