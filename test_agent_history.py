"""Mocked pipeline regression: verifies the historical path still invokes Lead and Writer.
This tests Python control flow, not the actual SDK, LLM or DuckDB integration.
Run: uv run python test_agent_history.py
"""
import asyncio
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import patch
from runtime.research_state import ResearchState
from runtime.findings import compact
from schemas import TravelOutput
from test_stability_patch import TRIP, PROMPT, MAPPINGS


def run_case(fail=False):
    steps=[]; events=[]
    hooks=SimpleNamespace(tool_calls=[],lead_dispatches=0)
    state=ResearchState(TRIP,events.append)
    data={'scope':{'months':[12,1],'prefecture':'Tokyo','first_year':2023,'last_year':2025},
          'price_index_sql_result':{'rows':[[12,104.0,3,2023,2025],[1,88.0,3,2023,2025]]},
          'room_occupancy_sql_result':{'rows':[[12,77.0,3,2023,2025],[1,66.0,3,2023,2025]]}}
    class Runner:
        @staticmethod
        async def run(agent,prompt,context,hooks,max_turns):
            steps.append(agent)
            if agent=='Lead':
                # Simulate the dispatch tool and researcher result; these are fixtures, not real model calls.
                assert context.research_scope=='sql_only'
                hooks.lead_dispatches+=1
                call={'name':'compare_monthly_accommodation','agent':'Conditions Agent · 1','result':json.dumps(data),'status':'ok'}
                hooks.tool_calls.append(call)
                context.findings.append(compact('Conditions Agent · 1','conditions','','Compare months','completed','Historical result.\nUNRESOLVED: none\nFURTHER_RESEARCH: not_useful',[call]))
                return SimpleNamespace(final_output='DONE')
            assert '77.0' in prompt and '88.0' in prompt
            if fail: raise TimeoutError('fixture timeout')
            return SimpleNamespace(final_output=TravelOutput(reply='Writer analysis',workspace_action='keep'))
    fake_agents=ModuleType('agents');fake_agents.Runner=Runner
    fake_sql=ModuleType('tools.text2sql');fake_sql.MAPPINGS=MAPPINGS
    with patch.dict(sys.modules,{'agents':fake_agents,'tools.text2sql':fake_sql}):
        spec=importlib.util.spec_from_file_location('_test_pipeline',Path(__file__).parent/'pipeline.py')
        pipeline=importlib.util.module_from_spec(spec);spec.loader.exec_module(pipeline)
        out,writer_ran=asyncio.run(pipeline.run_pipeline('Lead','Writer',PROMPT,state,hooks,[],events.append))
        assert steps==['Lead','Writer'] and writer_ran
        assert out.workspace_action=='replace' and out.blocks[0].rows[0][2].startswith('77.00%')
        if fail:
            assert 'Writer could not complete' in out.reply and state.termination_reason=='writer_failed_verified_table'
            assert any(e.get('type')=='agent_failed' for e in events)
        else: assert out.reply=='Writer analysis'
        steps.clear()
        edit,_=asyncio.run(pipeline.run_pipeline('Lead','Writer','Please add my concert on December 29, 2026 to my calendar. No research is needed.',ResearchState(TRIP),SimpleNamespace(tool_calls=[],lead_dispatches=0),[],lambda e:None))
        assert not steps and edit.calendar_changes

if __name__=='__main__':
    run_case();run_case(True);print('PASS mocked Lead/Writer path, verified table, explicit writer-failure fallback, and direct calendar edit')
