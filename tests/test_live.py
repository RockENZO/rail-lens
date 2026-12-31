from uuid import uuid4
import pytest
from pydantic import ValidationError
from backend.workbench.live.contracts import Config,Event,Frame,now

def test_contract():
    for change in [dict(seq=0),dict(timestamp='2026-01-01T10:00:00'),dict(voltage=float('nan')),dict(voltage_unit='W')]:
        with pytest.raises(ValidationError):
            Frame.model_validate(dict({'seq':1,'timestamp':now()},**change))
    with pytest.raises(ValidationError):
        Config(board_id='a',rail='VDD',source='csv')
    e=Event(session_id=uuid4(),board_id='a',kind='samples',cursor=1,data={})
    assert Event.model_validate_json(e.model_dump_json())==e
