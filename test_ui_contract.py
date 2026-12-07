"""Offline schema checks. Run with uv run python test_ui_contract.py."""
from pydantic import ValidationError
from travel_context import TravelContext, Priority
from schemas import TravelOutput

def main():
    t = TravelContext(priorities=[Priority(name='Cost',rank=1,score=95),Priority(name='Weather',rank=1,score=70)], must_follow='Arrive by May 16')
    assert [p['rank'] for p in t.prompt_data()['priorities']] == [1,1]
    t.priority_mode = 'score'
    assert t.prompt_data()['priorities'][0]['score'] == 95
    assert 'rank' not in t.prompt_data()['priorities'][0]
    out = TravelOutput.model_validate({'reply':'Example comparison','workspace_action':'replace','blocks':[{'kind':'calendar','title':'Dates','calendar_month':'2027-05','calendar_days':[{'date':'2027-05-17','status':'required','label':'Concert'}]},{'kind':'table','title':'Prices','columns':['Hotel','Quote'],'rows':[['Example','Not searched']]}]})
    assert out.blocks[0].calendar_days[0].status == 'required'
    assert TravelOutput(reply='Hello').workspace_action == 'keep'
    try:
        Priority(name='Cost',score=101)
    except ValidationError:
        pass
    else:
        raise AssertionError('Invalid score accepted')
    print('PASS: TravelContext ranking/scoring, structured workspace data, and input validation. No API calls.')

if __name__ == '__main__':
    main()
