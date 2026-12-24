import csv,io,sqlite3,unittest,zipfile
from seed_analytics import connect,import_zip,stats,browse,cols,FINANCE,STATISTICS

def archive(tables):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
        for t,rows in tables.items():
            s=io.StringIO();w=csv.writer(s);w.writerow([c for c,_ in cols(t)]);w.writerows(rows);z.writestr(t+'.csv',s.getvalue())
    return b.getvalue()

def finance(day,extra=False):
    h=day*24
    tx=[(h,day,'in',5,'Sale','Buyer','Shop','Widget',1,'completed')]*2
    if extra:tx.append((h,day,'in',3,'Tax','Buyer','Shop','','','completed'))
    c=[('Sale',10,0)]+([('Tax',3,0)] if extra else [])
    return archive({'transactions':tx,'categories':c,'balance':[(h,day,110+(3 if extra else 0),10+(3 if extra else 0),0)]})

def later(day,prior,independent=False):
    a=prior*24;b=day*24
    return archive({'transactions':[(a,prior,'in',5,'Sale','Buyer','Shop','Widget',1,'completed')]*2+[(a,prior,'in',3,'Tax','Buyer','Shop','','','completed'),(b,day,'out',4,'Wage','Shop','Worker','','','completed')],
      'categories':[('Sale',10,0),('Tax',3,0),('Wage',0,4)],
      'balance':[(a,prior,113,13,0),(b,day,109,0,4)]})

class ImportTests(unittest.TestCase):
    def setUp(self):self.db=connect(':memory:')
    def add(self,data,day,entity='Shop',kind='business'):return import_zip(self.db,data,f'test-day{day}.zip',entity,kind)
    def test_overlap_and_reverse_order(self):
        for backward in (False,True):
            self.db=connect(':memory:')
            reports=[(finance(100),100),(later(101,100),101)]
            for a,d in (reversed(reports) if backward else reports):self.add(a,d)
            self.assertEqual(self.add(*reports[0])['status'],'already imported')
            f=stats(self.db,'Shop','business')['finance']
            self.assertEqual((f['transactions'],f['income'],f['expenditure'],f['latest_balance'][0]['closing_balance']),(4,13,4,109))
            rows=browse(self.db,'Shop','business','transactions')
            self.assertEqual(sum(r['category']=='Sale' for r in rows),2)
    def test_same_end_conflict_is_atomic(self):
        self.add(finance(100),100)
        with self.assertRaises(ValueError):self.add(finance(100,True),100)
        self.assertEqual(self.db.execute('SELECT count(*) FROM reports').fetchone()[0],1)
    def test_entity_isolation(self):
        self.add(finance(100),100)
        self.add(finance(100),100,'Other')
        self.assertEqual(stats(self.db,'Other','business')['finance']['transactions'],2)
    def test_missing_member(self):
        with self.assertRaises(ValueError):self.add(archive({'balance':[]}),100)
    def test_empty_deaths_and_resource_multiplicity(self):
        h=2400
        t={k:[] for k in STATISTICS}
        t['stats']=[(h,100,1,.5,1,.4,1,2,10,5,'','',1,2,3)]
        t['resources']=[(h,100,'stock','Wood',10),(h,100,'used','Wood',2),(h,100,'used','Wood',2)]
        self.add(archive(t),100,'Town','society')
        d=stats(self.db,'Town','society')['society']
        self.assertEqual(d['resource_flows'][0]['amount'],4)
        self.assertEqual(d['stock_latest'][0]['quantity'],10)
        self.assertIsNone(d['series'][0]['SocietyGDP'])
        self.assertEqual(d['deaths'],[])
    def test_finance_reconciliation_rejection(self):
        broken=archive({'transactions':[(2400,100,'in',5,'Sale','A','B','','','completed')],'categories':[('Sale',5,0)],'balance':[(2400,100,10,6,0)]})
        with self.assertRaises(ValueError):self.add(broken,100)
        self.assertEqual(self.db.execute('SELECT count(*) FROM reports').fetchone()[0],0)
if __name__=='__main__':unittest.main()
