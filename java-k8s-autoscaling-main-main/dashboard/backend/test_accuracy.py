import json
import math
import unittest
from unittest.mock import patch

import httpx

from . import accuracy as a


def point(t, prediction, actual):
    return dict(origin_ms=t,issued_ms=t+500,predicted=prediction,actual=actual,
                observed_ms=t+10000,horizon_s=10)


class AccuracyTest(unittest.TestCase):
    def test_alignment_dedup_and_boundaries(self):
        points = [point(20000,1,5),point(10000,3,0),point(9999,10,2),point(20001,1,2),
                  dict(point(10000,100,0),issued_ms=10999),dict(point(15000,5,4),issued_ms=25000),
                  dict(point(11000,2,5),observed_ms=21001),point(13000,float("nan"),4),
                  point(14000,0,-1),point(16000,4,None),dict(point(18000,2,1),horizon_s=9)]
        trace=a.evaluate(points,10,10000,30000)
        self.assertEqual(trace["count"],2)
        self.assertEqual([p["target_ms"] for p in trace["points"]],[20000,21000,24000,26000,30000])
        self.assertEqual(trace["mae"],3.5)
        self.assertAlmostEqual(trace["rmse"],math.sqrt(12.5))
        self.assertEqual(a.evaluate(trace["points"],10,10000,30000),trace)

    def test_no_pairs(self):
        result=a.evaluate([point(15000,2,None)],10,10000,30000)
        self.assertEqual((result["count"],result["mae"],result["rmse"]),(0,None,None))

    def test_exact_query_and_collection(self):
        p=point(10123,3,None)
        record=dict(run_id="test",load_started_at="1970-01-01T00:00:10+00:00",
                    load_ended_at="1970-01-01T00:00:30+00:00")
        def respond(request):
            self.assertEqual(request.url.params["time"],"20.123")
            self.assertEqual(request.url.params["query"],a.runner.RPS)
            return httpx.Response(200,json={"status":"success","data":{"result":[{"value":[20.123,"2"]}]}})
        client=httpx.Client(base_url="http://localhost",transport=httpx.MockTransport(respond))
        with patch.object(a.runner,"kubectl",return_value="noise\nLAB_FORECAST "+json.dumps(p)), \
             patch.object(a.httpx,"Client",return_value=client):
            trace=a.collect(record,10,"http://localhost")
        self.assertEqual(trace["mae"],1)
        self.assertEqual(trace["points"][0]["target_ms"],20123)
