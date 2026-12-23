using Autofac;
using BusinessLogic.BusinessObjects;
using BusinessLogic.Repo;
using BusinessLogic.Scheduler;
using BusinessLogic.Services.FincorePy;
using BusinessObjects;
using BusinessObjects.BusinessObjects;

namespace BusinessLogic;

public class BusinessLogicModule : Module
{

    protected override void Load(ContainerBuilder builder)
    {
        builder.RegisterType<XTradeConfig>().AsSelf().SingleInstance();
        builder.RegisterType<SchedulerService>().AsSelf().SingleInstance();
        builder.RegisterType<MainService>().As<IMainService>().SingleInstance();
        builder.RegisterType<DataService>().AsSelf().SingleInstance();
        builder.RegisterType<RatesService>().AsSelf().SingleInstance();
        builder.RegisterType<ServerSignalsHandler>().As<ISignalHandler>().SingleInstance();
        builder.RegisterType<ProcessImpersonation>().AsSelf().SingleInstance();
        builder.RegisterType<FincorePyProxy>().As<IFincorePyProxy>().SingleInstance();
    }
}
