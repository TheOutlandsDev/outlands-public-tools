SELECT OwnerRole, PlanName, Contact, ModifiedOn, ActivityName, Description, Resource, Reference, ScheduleType
FROM FictionalActivities
WHERE ModifiedOn >= @StartDate AND ModifiedOn < @EndDate;
