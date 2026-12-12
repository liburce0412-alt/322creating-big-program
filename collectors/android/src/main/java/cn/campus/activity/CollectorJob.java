package cn.campus.activity;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

public final class CollectorJob extends JobService {
    private static final int CAPTURE = 2301;
    private static final int SYNC = 2302;
    private final Map<Integer, JobParameters> running = new ConcurrentHashMap<>();
    private final Handler main = new Handler(Looper.getMainLooper());
    private enum Result { DONE, MORE, RETRY }

    static void scheduleCapture(Context context) {
        JobScheduler jobs = context.getSystemService(JobScheduler.class);
        if (jobs.getPendingJob(CAPTURE) == null) {
            jobs.schedule(new JobInfo.Builder(CAPTURE, new ComponentName(context, CollectorJob.class))
                    .setPeriodic(15 * 60_000L).setPersisted(true).build());
        }
    }

    static void cancelCapture(Context context) {
        context.getSystemService(JobScheduler.class).cancel(CAPTURE);
    }

    static void scheduleSync(Context context, Store store) {
        Backend.Connection account = Backend.connection(store);
        if (!account.authenticated()) return;
        JobScheduler jobs = context.getSystemService(JobScheduler.class);
        if (store.pendingCount(account.owner) > 0 && jobs.getPendingJob(SYNC) == null) {
            jobs.schedule(new JobInfo.Builder(SYNC, new ComponentName(context, CollectorJob.class))
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true)
                    .setBackoffCriteria(30_000, JobInfo.BACKOFF_POLICY_EXPONENTIAL).build());
        }
    }

    static boolean sync(Store store) {
        return syncBatch(store) != Result.DONE;
    }

    private static Result syncBatch(Store store) {
        try {
            return Backend.upload(store) ? Result.MORE : Result.DONE;
        } catch (Backend.HttpError e) {
            if (e.status != 401) store.status("同步失败 · " + e.getMessage());
            return e.status == 408 || e.status == 429 || e.status >= 500 ? Result.RETRY : Result.DONE;
        } catch (Exception e) {
            store.status("待重试 · " + e.getMessage());
            return Result.RETRY;
        }
    }

    static void refresh(Context context, Store store) {
        Context app = context.getApplicationContext();
        Store.worker.execute(() -> {
            if (store.enabled(store.owner())) scheduleCapture(app);
            capture(app, store);
        });
    }

    private static Result capture(Context context, Store store) {
        try {
            Recorder.collect(context, store);
            if (store.enabled(store.owner())) RecordingNotice.show(context);
            scheduleSync(context, store);
            return Result.DONE;
        } catch (RuntimeException e) {
            store.status("采集异常 · " + e.getMessage());
            return Result.RETRY;
        }
    }

    @Override public boolean onStartJob(JobParameters params) {
        running.put(params.getJobId(), params);
        runBatch(params);
        return true;
    }

    private void runBatch(JobParameters params) {
        int id = params.getJobId();
        Store.worker.execute(() -> {
            if (running.get(id) != params) return;
            Store store = Store.get(this);
            Result result = id == CAPTURE ? capture(this, store) : syncBatch(store);
            main.post(() -> {
                if (running.get(id) != params) return;
                // Yield to pause/logout between batches. Only failures should trigger OS backoff.
                if (result == Result.MORE) runBatch(params);
                else {
                    running.remove(id);
                    jobFinished(params, result == Result.RETRY);
                }
            });
        });
    }

    @Override public boolean onStopJob(JobParameters params) {
        running.remove(params.getJobId());
        return true;
    }
}
