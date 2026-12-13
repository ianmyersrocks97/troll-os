"""Exact normalized facts plus verbatim, offset-checked supporting spans."""
import json, re, unicodedata

def normalize(value):
    if not isinstance(value,str): raise ValueError('fact value must be a string')
    return ' '.join(unicodedata.normalize('NFKC',value).casefold().split())

def check(document, expected, completion):
    try:
        if not isinstance(completion,str) or len(completion)>50000: raise ValueError('bounded JSON required')
        def unique(pairs):
            result={}
            for k,v in pairs:
                if k in result:raise ValueError('duplicate JSON key')
                result[k]=v
            return result
        output=json.loads(completion,object_pairs_hook=unique)
        if not isinstance(output,dict) or set(output)!=set(expected): raise ValueError('exact fact schema required')
        for field,want in expected.items():
            got=output[field]
            if want is None:
                if got is not None: raise ValueError('missing facts must be null')
                continue
            if not isinstance(got,dict) or set(got)!={'status','spans'}: raise ValueError('fact shape')
            if got['status']!=want['status'] or not isinstance(got['spans'],list): raise ValueError('status mismatch')
            if len(got['spans'])!=len(want['spans']): raise ValueError('missing or extra supporting span')
            actual=[]
            for span in got['spans']:
                if not isinstance(span,dict) or set(span)!={'value','quote','start','end'}: raise ValueError('span shape')
                start,end=span['start'],span['end']
                if type(start) is not int or type(end) is not int or not 0<=start<end<=len(document): raise ValueError('invalid offsets')
                if not isinstance(span['quote'],str) or document[start:end]!=span['quote']: raise ValueError('quote not verbatim at offsets')
                if normalize(span['quote'])!=normalize(span['value']): raise ValueError('value not supported by quoted span')
                actual.append((normalize(span['value']),start,end))
            gold=sorted((normalize(s['value']),s['start'],s['end']) for s in want['spans'])
            if sorted(actual)!=gold: raise ValueError('fact/span mismatch')
        return True,'exact facts and cited offsets match'
    except (ValueError,TypeError,KeyError,OverflowError) as e:
        return False,str(e)
