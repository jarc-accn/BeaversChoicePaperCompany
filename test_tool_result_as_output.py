"""Test: does pydantic-ai return a tool's result as the agent's structured
output when output_type matches the tool return type?

Setup:
  - OpenAIChatModel('qwen3:4b', OpenAIProvider(base_url='http://127.0.0.1:11434/v1', api_key='ollama'))
  - Agent output_type = MyModel(a: int, b: str)
  - One @agent.tool_plain returning MyModel(a=7, b='hello')
  - tool_choice='required'
  - run_sync, prompt to call the tool and return its result
"""

import os
import sys

os.environ['PYDANTIC_AI_NO_BANNER'] = '1'

from pydantic import BaseModel

from pydantic_ai import Agent
from pydantic_ai.exceptions import UserError
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.capabilities.abstract import AbstractCapability
from pydantic_ai._run_context import RunContext

RESULTS = open('results.txt', 'w', encoding='utf-8')


def log(*args):
    line = ' '.join(str(a) for a in args)
    print(line)
    RESULTS.write(line + '\n')
    RESULTS.flush()


class MyModel(BaseModel):
    a: int
    b: str


EXPECTED = MyModel(a=7, b='hello')

model = OpenAIChatModel(
    'qwen3:4b',
    provider=OpenAIProvider(
        base_url='http://127.0.0.1:11434/v1',
        api_key='ollama',
    ),
)


def build_agent():
    agent = Agent(model=model, output_type=MyModel)

    @agent.tool_plain
    def get_result() -> MyModel:
        return MyModel(a=7, b='hello')

    return agent


def report(label, res):
    log(f'--- {label} ---')
    log('res.output =', res.output)
    log('type(res.output) =', type(res.output))
    log('res.output == EXPECTED:', res.output == EXPECTED)
    log('res.output.a == 7:', getattr(res.output, 'a', None) == 7)
    log("res.output.b == 'hello':", getattr(res.output, 'b', None) == 'hello')
    log('isinstance(res.output, MyModel):', isinstance(res.output, MyModel))
    log('type(res.output) is MyModel:', type(res.output) is MyModel)


# Attempt 1: literal static tool_choice='required'
log('=== Attempt 1: static tool_choice="required" ===')
agent1 = build_agent()
try:
    res1 = agent1.run_sync(
        'Call the get_result tool and return its result as the structured output.',
        model_settings={'tool_choice': 'required'},
    )
    report('run_sync static required', res1)
except UserError as exc:
    log('UserError (expected in pydantic-ai v2):', str(exc))
except Exception as exc:  # noqa: BLE001
    log(f'RUN FAILED {type(exc).__name__}: {exc}')


# Attempt 2: supported equivalent - force tool_choice='required' on step 1,
# then 'auto' so the model can emit the final structured output.
class ForceToolFirstStep(AbstractCapability[None]):
    def get_model_settings(self):
        def settings(ctx: RunContext[None]) -> dict:
            if getattr(ctx, 'run_step', 0) == 0:
                return {'tool_choice': 'required'}
            return {'tool_choice': 'auto'}
        return settings


log('=== Attempt 2: per-step tool_choice required(step1), auto(later) ===')
agent2 = build_agent()
try:
    res2 = agent2.run_sync(
        'Call the get_result tool and return its result as the structured output.',
        capabilities=[ForceToolFirstStep()],
    )
    report('run_sync per-step required', res2)
except UserError as exc:
    log('UserError:', str(exc))
except Exception as exc:  # noqa: BLE001
    log(f'RUN FAILED {type(exc).__name__}: {exc}')

log('=== Done ===')
RESULTS.close()
