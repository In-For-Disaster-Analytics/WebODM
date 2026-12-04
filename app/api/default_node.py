"""The processing node new tasks start on (fork, UX-11; UI/UX plan WS0.4, setup-3).

`WO_DEFAULT_PROCESSING_NODE` names it, by node ID or by `hostname[:port]`.
The processing-node API reports it as `default: true`, and the task form
selects it unless the task already has a node
(app/static/app/js/classes/ProcessingNodeChoice.js). Empty means no default.
"""
from django.conf import settings


def is_default_processing_node(node):
    value = (getattr(settings, 'DEFAULT_PROCESSING_NODE', '') or '').strip()
    if not value:
        return False
    if value.isdigit():
        return node.id == int(value)
    host, _, port = value.partition(':')
    return node.hostname == host and (not port or str(node.port) == port)
