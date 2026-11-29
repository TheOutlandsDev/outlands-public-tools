DECLARE @startdate datetime2 = ?;
DECLARE @enddate datetime2 = ?;
SELECT Name, TargetEntityId, MaterialName, Value
FROM FictionalCapture
WHERE CapturedAt >= @startdate AND CapturedAt <= @enddate;
