"""Offline regressions for deterministic edits, SQL scope and monthly tables.
Run with uv run python test_stability_patch.py. Fixture values are synthetic.
"""
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from travel_context import TravelContext
from schemas import TravelOutput, WorkspaceBlock
from runtime.local_actions import local_edit
from runtime.local_statistics import comparison_spec, comparison_output, verified_comparison_output, PRICE_SQL, OCCUPANCY_SQL
from runtime.research_scope import request_scope, scope_allows_tool
from research_agents.routing import validate_ownership
from runtime.output_guard import guard_output

TRIP = TravelContext(destination='Tokyo', travel_window='December 25, 2026 to January 17, 2027', nice_to_have='Existing preference')
PROMPT = 'Historically, how do accommodation prices and room occupancy rates compare between December and January? Please use historical data only and display the comparison as a table in the Workspace. Do not search for live hotel prices.'
MAPPINGS = json.loads((Path(__file__).parent/'data/travel_mappings.json').read_text())

def test_calendar():
    q = 'Please add my concert on December 29, 2026 to my calendar. No research is needed.'
    out = local_edit(q,TRIP,[])
    assert out.calendar_changes[0].start_date == out.calendar_changes[0].end_date == '2026-12-29'
    assert out.calendar_changes[0].title == 'concert'
    snap = [{'id':'e1','origin':'user','title':'concert','start':'2026-12-29','end':'2026-12-29'}]
    assert not local_edit(q,TRIP,snap).calendar_changes
    assert local_edit('Please remove my personal concert entry on December 29 from the calendar. No research is needed.',TRIP,snap).calendar_changes[0].ids == ['e1']
    assert not local_edit('Add dinner on February 30, 2027 to my calendar.',TRIP,[]).calendar_changes
    assert local_edit('Find concert events in Tokyo',TRIP,[]) is None

def test_context():
    p=local_edit('I prefer staying in Ikebukuro, but I am willing to stay elsewhere if airport transportation is more convenient. Please save this preference. No research is needed.',TRIP,[])
    assert p.context_changes[0].value.startswith(TRIP.nice_to_have+'\n')
    assert 'Apply changes' in p.reply
    d=local_edit('I have decided to travel from December 25 to December 30, 2026. Please update my travel dates and add this trip to my calendar. No research is needed.',TRIP,[])
    assert d.context_changes[0].value=='2026-12-25 to 2026-12-30'
    assert d.calendar_changes[0].end_date=='2026-12-30'

def test_scope():
    assert request_scope(PROMPT)=='sql_only'
    assert request_scope('Given my flexible time period, based on the previous data, when would be the best time to travel to avoid peak tourist periods or public holidays?')=='sql_only'
    assert request_scope('Find hotels with direct airport bus service. Do not search for room rates.')=='no_booking'
    assert request_scope('Compare live flight prices and historical crowd levels')=='any'
    assert not scope_allows_tool('sql_only','search_japan_hotels')
    assert scope_allows_tool('sql_only','run_sql')
    assert scope_allows_tool('sql_only','compare_monthly_accommodation')
    assert validate_ownership('conditions',PROMPT) is None
    assert validate_ownership('booking',PROMPT)
    assert validate_ownership('conditions','Find live hotel prices in Tokyo')

def test_monthly_aggregates():
    spec=comparison_spec(PROMPT,TRIP,MAPPINGS)
    assert spec=={'months':[12,1],'prefecture':'Tokyo','first_year':2023,'last_year':2025}
    assert comparison_spec(PROMPT.replace('between December and January','between December and January in Tokyo and Osaka'),TRIP,MAPPINGS) is None
    con=sqlite3.connect(':memory:')
    con.executescript('CREATE TABLE hotel_price_index(year INTEGER,month INTEGER,relative_price_index REAL); CREATE TABLE accommodation_monthly(year INTEGER,month INTEGER,prefecture TEXT,room_occupancy_pct REAL);')
    for y in range(2023,2026):
        for m,p,o in [(12,104,77),(1,88,66)]:
            con.execute('INSERT INTO hotel_price_index VALUES (?,?,?)',(y,m,p))
            con.execute('INSERT INTO accommodation_monthly VALUES (?,?,?,?)',(y,m,'Tokyo',o))
            con.execute('INSERT INTO accommodation_monthly VALUES (?,?,?,?)',(y,m,'Osaka',22))
    con.execute('UPDATE accommodation_monthly SET room_occupancy_pct=NULL WHERE year=2024 AND month=1 AND prefecture=\'Tokyo\'')
    args=[2023,2025,12,1]
    p={'rows':con.execute(PRICE_SQL,args).fetchall()};o={'rows':con.execute(OCCUPANCY_SQL,args+['Tokyo']).fetchall()}
    r=comparison_output(spec,p,o)
    assert r.workspace_action=='replace' and r.blocks[0].rows[0][2].startswith('77.00%')
    assert r.blocks[0].rows[1][2].startswith('66.00% (2 annual observations')
    assert '11.00 percentage points lower' in r.reply
    partial=comparison_output(spec,p,{'error':'fixture error'})
    assert partial.blocks[0].rows[0][2]=='Unavailable' and 'did not return usable values' in partial.reply
    con.close()

def test_verified_projection_requires_real_matching_tool_evidence():
    spec=comparison_spec(PROMPT,TRIP,MAPPINGS)
    data={'scope':spec,'price_index_sql_result':{'rows':[[12,104.0,3,2023,2025],[1,88.0,3,2023,2025]]},
          'room_occupancy_sql_result':{'rows':[[12,77.0,3,2023,2025],[1,66.0,3,2023,2025]]}}
    call={'name':'compare_monthly_accommodation','agent':'Conditions Agent · 1','result':json.dumps(data)}
    out=verified_comparison_output(PROMPT,TRIP,MAPPINGS,[call])
    assert out and out.blocks[0].rows[0][2].startswith('77.00%')
    assert verified_comparison_output(PROMPT,TRIP,MAPPINGS,[]) is None
    assert verified_comparison_output(PROMPT,TRIP,MAPPINGS,[dict(call,agent='Booking Agent · 1')]) is None
    wrong=dict(data,scope=dict(spec,prefecture='Osaka'))
    assert verified_comparison_output(PROMPT,TRIP,MAPPINGS,[dict(call,result=json.dumps(wrong))]) is None
    assert verified_comparison_output(PROMPT.replace('as a table','as a chart'),TRIP,MAPPINGS,[call]) is None

def test_output_guard():
    hooks=SimpleNamespace(tool_calls=[])
    out=guard_output(TravelOutput(reply='I have added your concert.',workspace_action='keep'),hooks,'Please add my concert on December 29, 2026 to my calendar.',[])
    assert 'Nothing was changed' in out.reply
    out=guard_output(TravelOutput(reply='Here is the comparison.',workspace_action='keep',blocks=[WorkspaceBlock(kind='table',title='Comparison',columns=['X'],rows=[['1']])]),hooks)
    assert out.workspace_action=='replace'

if __name__=='__main__':
    for name,fn in sorted(list(globals().items())):
        if name.startswith('test_'):
            fn();print('PASS',name)
