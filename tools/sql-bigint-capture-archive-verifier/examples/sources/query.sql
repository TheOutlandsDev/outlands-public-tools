SELECT Name, TargetEntityId, MaterialName, Value
FROM FictionalCapture
WHERE CapturedAt >= @startdate AND CapturedAt <= @enddate;
