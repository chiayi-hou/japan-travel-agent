"""Offline schema checks.
Run with uv run python test_ui_contract.py.
"""

from pydantic import ValidationError
from travel_context import TravelContext
from schemas import TravelOutput


def main():
    preference = (
        "I prefer lower prices, but I am willing "
        "to spend an extra NT$1,000 to avoid public holidays."
    )

    t = TravelContext(
        must_follow='Arrive by May 16',
        nice_to_have=preference
    )

    data = t.prompt_data()

    assert data['must_follow'] == 'Arrive by May 16'
    assert data['nice_to_have'] == preference
    assert 'priorities' not in data
    assert 'priority_mode' not in data

    # Older saved trips remain compatible.
    old_trip = TravelContext(
        priority_mode='score',
        priorities=[
            {
                'name': 'Cost',
                'rank': 1,
                'score': 95
            }
        ],
        nice_to_have=preference
    )

    assert 'priorities' not in old_trip.prompt_data()
    assert old_trip.prompt_data()['nice_to_have'] == preference

    out = TravelOutput.model_validate({
        'reply': 'Example comparison',
        'workspace_action': 'replace',
        'blocks': [
            {
                'kind': 'calendar',
                'title': 'Dates',
                'calendar_month': '2027-05',
                'calendar_days': [
                    {
                        'date': '2027-05-17',
                        'status': 'required',
                        'label': 'Concert'
                    }
                ]
            },
            {
                'kind': 'table',
                'title': 'Prices',
                'columns': ['Hotel', 'Quote'],
                'rows': [['Example', 'Not searched']]
            }
        ]
    })

    assert out.blocks[0].calendar_days[0].status == 'required'
    assert TravelOutput(reply='Hello').workspace_action == 'keep'

    try:
        TravelContext(nice_to_have='x' * 6001)
    except ValidationError:
        pass
    else:
        raise AssertionError('Invalid preference length accepted')

    print(
        'PASS: Travel preferences, legacy compatibility, '
        'structured workspace data, and input validation. '
        'No API calls.'
    )


if __name__ == '__main__':
    main()