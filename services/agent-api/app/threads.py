from fastapi import HTTPException

from .guards import scrub


def config(sub, thread_id):
    return {'configurable': {'thread_id': f'{sub}:{thread_id}'}}


async def snapshot(graph, sub, thread_id):
    state = await graph.aget_state(config(sub, thread_id))
    if not state.values:
        raise HTTPException(404, 'Thread not found')
    return state


def render(state, thread_id):
    messages = state.values.get('messages', [])
    return {'thread_id': thread_id, 'messages': len(messages),
            'checkpoint_id': state.config['configurable'].get('checkpoint_id'),
            'last': [{'type': m.type, 'content': scrub(m.content)} for m in messages[-4:]]}
