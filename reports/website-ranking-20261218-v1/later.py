"""Read a fully graded edition without reranking or modifying the published record."""
from evaluate import *
from follow import read_grade
def later(s,ref,digest):
    control=read_grade(s,ref,digest)
    new=report([s])
    for a in METHODS[:3]:
        for sd in SIDES:
            assert new['ranking'][sd]['12'][a]['own']==control['results']['arms'][a][sd]['own']
        assert new['ranking']['under']['6'][a]['own']==control['results']['arms'][a]['six']['own']
    return dict(revision=ref,grade=digest,ranks=HASH,results=new,origin=s['source'])
if __name__=='__main__':
    s=reopen()[-1]
    assert s['w']==15
    body=encode(later(s,sys.argv[1],sys.argv[2]))
    with Path(sys.argv[3]).open('xb') as f:f.write(body)
