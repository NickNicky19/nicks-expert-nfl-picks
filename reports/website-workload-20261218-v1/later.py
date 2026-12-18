"""Extend the Website grade readback to the new lists. No network, writes once."""
from analyze import *
from follow import read_grade
def grade(s,ref,digest):
    original=read_grade(s,ref,digest)
    results=gradeset([s])
    for a in ('full','role','raw'):
        for k in ('over','under','six'):
            assert original['results']['arms'][a][k]['own']==results['selection'][a][k]['own']
    original.update(results=results,shadow=HASH)
    return original
if __name__=='__main__':
    s=load()[-1];assert s['w']==15
    outcome=grade(s,sys.argv[1],sys.argv[2])
    with Path(sys.argv[3]).open('xb') as f:f.write(encode(outcome))
