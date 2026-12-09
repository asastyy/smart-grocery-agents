"""No live requests: verify the diagnostic cannot hide a fallback or change models."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT=Path(__file__).resolve().parents[1]


def checker(monkeypatch, *, response='OK', error=None):
    spec=importlib.util.spec_from_file_location('check_gemini',ROOT/'scripts/check_gemini_connection.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    monkeypatch.setenv('LLM_API_KEY','synthetic-private-test-key')
    monkeypatch.setenv('LLM_MODEL','gemini-configured-test-model')
    monkeypatch.setenv('LLM_BASE_URL',module.GEMINI_URL)
    sent=[];settings=[]
    class Client:
        def __init__(self,**kwargs):
            settings.append(kwargs);self.chat=SimpleNamespace(completions=self)
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def create(self,**kwargs):
            sent.append(kwargs)
            if error:raise error
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=response))])
    monkeypatch.setattr('openai.OpenAI',Client)
    monkeypatch.setattr(module,'load_dotenv',lambda *a,**kw:None)
    return module,sent,settings


def test_uses_configured_model_once_without_changing_process_configuration(monkeypatch,capsys):
    module,sent,settings=checker(monkeypatch)
    monkeypatch.setenv('MOCK_LLM','true')
    assert module.main()==0
    result=json.loads(capsys.readouterr().out)
    assert result['model']=='gemini-configured-test-model'
    assert result['api_calls']==1 and result['response_received'] and not result['fallback']
    assert len(sent)==1 and sent[0]['model']==result['model']
    assert settings[0]['max_retries']==0 and settings[0]['timeout']==20
    import os
    assert os.environ['MOCK_LLM']=='true'
    assert 'synthetic-private-test-key' not in json.dumps(result)


@pytest.mark.parametrize('field,value', [('LLM_API_KEY',''),('LLM_MODEL','other-model'),('LLM_BASE_URL','https://example.com')])
def test_missing_or_wrong_config_does_not_send_a_request(monkeypatch,capsys,field,value):
    module,sent,_=checker(monkeypatch);monkeypatch.setenv(field,value)
    assert module.main()==1 and sent==[]
    assert not json.loads(capsys.readouterr().out)['response_received']


def test_api_error_is_not_success_and_does_not_leak_error_message(monkeypatch,capsys):
    module,sent,_=checker(monkeypatch,error=RuntimeError('synthetic-private-test-key'))
    assert module.main()==1 and len(sent)==1
    output=capsys.readouterr().out
    assert 'synthetic-private-test-key' not in output
    assert json.loads(output)['error_type']=='RuntimeError'


def test_empty_response_is_not_replaced_with_a_successful_fallback(monkeypatch,capsys):
    module,sent,_=checker(monkeypatch,response=None)
    assert module.main()==1 and len(sent)==1
    assert not json.loads(capsys.readouterr().out)['response_received']
