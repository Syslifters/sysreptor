import functools

from sysreptor.ai.agents.base import agent_stream, get_chat_history
from sysreptor.ai.agents.project import init_agent_project_agent, init_agent_project_ask


@functools.cache
def get_agent(agent: str):
    agents = {
        'project_ask': init_agent_project_ask,
        'project_agent': init_agent_project_agent,
    }

    init_agent = agents.get(agent)
    if not init_agent:
        raise ValueError(f'Unknown agent "{agent}"')

    return init_agent()


__all__ = [
    'get_agent',
    'agent_stream',
    'get_chat_history',
]
