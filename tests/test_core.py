import unittest
import pandas as pd
from src24.core import DAY, demo_data, errors, features, hourly, split
from src24.sources import station_row, weather_row


class Contract(unittest.TestCase):
    def setUp(self):
        self.raw = demo_data(15)

    def test_split(self):
        x,y,v,vy,base,p = split(self.raw)
        self.assertLess(x.index.max()+DAY,v.index.min())
        self.assertEqual(len(p),24)
        self.assertEqual(p.index[0]+DAY,self.raw.index[-1]+pd.Timedelta(hours=1))
        self.assertEqual(p.index[-1]+DAY,self.raw.index[-1]+DAY)
        pd.testing.assert_series_equal(vy.temp_c, self.raw.temp_c.reindex(v.index+DAY).set_axis(v.index))
        pd.testing.assert_series_equal(base.temp_c,self.raw.loc[v.index,"temp_c"])

    def test_missing_hour(self):
        t = self.raw.index[60]
        y = hourly(self.raw.drop(t))
        self.assertTrue(pd.isna(y.loc[t,"rain_event"]))
        self.assertTrue(pd.isna(y.shift(-24).loc[t-DAY,"temp_c"]))
        self.assertEqual(features(y).loc[t,"temp_c_missing"],1)
        self.assertEqual(features(y).loc[t,"temp_c"],y.temp_c.iloc[59])

    def test_no_peeking(self):
        t = self.raw.index[75]
        a = features(hourly(self.raw))
        self.raw.loc[self.raw.index>t,"temp_c"] += 20
        pd.testing.assert_frame_equal(a.loc[:t],features(hourly(self.raw)).loc[:t])

    def test_direction(self):
        self.assertEqual(errors([359],[1],"wind_deg")["mae"],2)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            hourly(pd.concat([self.raw,self.raw.tail(1)]))

    def test_clients(self):
        w = weather_row(dict(main=dict(temp=28,humidity=60),dt=0,wind=dict(speed=2,deg=15),
                             weather=[dict(main="Rain")]))
        self.assertIsNone(w["rain_mm"])
        a = station_row(dict(status="ok",data=dict(idx=1,city=dict(name="example"),aqi=80,
                             time=dict(iso="2025-01-01T05:00:00+05:00"))))
        self.assertEqual(a["observed_utc"].hour,0)
        with self.assertRaises(ValueError):
            station_row({"status":"error"})

if __name__=="__main__":
    unittest.main()
