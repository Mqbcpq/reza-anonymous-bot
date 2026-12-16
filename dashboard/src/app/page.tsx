import Link from "next/link";
import { redirect } from "next/navigation";
import { auth, signOut } from "../../auth";
import { getAdminData } from "../server/admin-api";
import { blockReportedSender, setChannelEnabled, setUserBlocked, updateReportStatus, updateConversation, assignConversation } from "../server/actions";

type Overview = Record<string, number>;
type Report = { id: number; reporter_user_id: number; route_message_id: number; status: string; created_at: string };
type Audit = { id: number; actor_user_id: number | null; event_type: string; created_at: string };
type AdminUser = { user_id: number; created_at: string; last_seen_at: string; blocked: boolean; anonymous_enabled: boolean; broadcast_enabled: boolean };
type Channel = { channel_id: number; enabled: boolean; created_at: string };
type Conversation = { public_ref: string; sender_user_id: number; status: string; category: string; priority: string; assigned_admin_id: number | null; message_count: number; created_at: string; updated_at: string; last_message_at: string };
type Feedback = { id: number; user_id: number; rating: number; category: string; comment: string | null; status: string; created_at: string };
type Analytics = { days: number; totals: Record<string, number>; daily: { date: string; conversations: number }[] };
type WorkerHealth = { workers: { name: string; last_seen_at: string; healthy: boolean }[]; queues: Record<string, number> };
type Scheduled = { id: number; created_by: number; scheduled_at: string; status: string };
type Poll = { id: number; question: string; status: string; created_at: string; recipients: number; delivered: number; failed: number };
type AdminAccount = { telegram_user_id: number; email: string | null; role: string; active: boolean; created_by: number | null; created_at: string };
type AutomationRule = { id: number; trigger_type: string; message_type: string | null; action_type: string; action_value: string; enabled: boolean; created_by: number; created_at: string };
type CurrentAdmin = { email: string; role: string; telegram_user_id: number; staging_mode: boolean };
type MarketSummary = { usd_toman: number; usdt_toman: number; usd_observed_at: string; assets: { symbol: string; price_usd: number; price_toman: number; price_usdt: number; observed_at: string }[] };

function Metric({ label, value }: { label: string; value?: number }) {
  return <article className="metric"><span>{label}</span><strong>{value ?? "—"}</strong></article>;
}

export default async function Home({ searchParams }: { searchParams: Promise<{ q?: string; status?: string; priority?: string; category?: string }> }) {
  const filters = await searchParams;
  const session = await auth();
  if (!session?.user?.email) redirect("/login");

  let overview: Overview | null = null;
  let reports: Report[] = [];
  let users: AdminUser[] = [];
  let channels: Channel[] = [];
  let conversations: Conversation[] = [];
  let feedback: Feedback[] = [];
  let analytics: Analytics | null = null;
  let health: WorkerHealth | null = null;
  let scheduled: Scheduled[] = [];
  let polls: Poll[] = [];
  let admins: AdminAccount[] = [];
  let automationRules: AutomationRule[] = [];
  let currentAdmin: CurrentAdmin | null = null;
  let market: MarketSummary | null = null;
  let audit: Audit[] = [];
  let apiError = "";
  try {
    const [overviewData, reportData, auditData, userData, channelData, currentAdminData] = await Promise.all([
      getAdminData<Overview>("overview"),
      getAdminData<{ items: Report[] }>("moderation/reports"),
      getAdminData<{ items: Audit[] }>("audit"),
      getAdminData<{ items: AdminUser[] }>("users"),
      getAdminData<{ items: Channel[] }>("channels"),
      getAdminData<CurrentAdmin>("me")
    ]);
    overview = overviewData;
    reports = reportData?.items ?? [];
    audit = auditData?.items ?? [];
    users = userData?.items ?? [];
    channels = channelData?.items ?? [];
    currentAdmin = currentAdminData;
  } catch {
    apiError = "اتصال به API برقرار نشد؛ تنظیمات سرور یا وضعیت API را بررسی کنید.";
  }
  try {
    const conversationQuery = new URLSearchParams();
    for (const key of ["q", "status", "priority", "category"] as const) {
      const value = filters[key]?.trim();
      if (value) conversationQuery.set(key, value);
    }
    const conversationData = await getAdminData<{ items: Conversation[] }>("conversations", conversationQuery);
    conversations = conversationData?.items ?? [];
  } catch {
    // Migration 006 may not yet be applied in a running environment; keep the rest of the dashboard usable.
    conversations = [];
  }

  try {
    const [feedbackData, analyticsData, healthData, scheduleData, pollData, adminData, automationData] = await Promise.all([
      getAdminData<{ items: Feedback[] }>("feedback"),
      getAdminData<Analytics>("analytics"),
      getAdminData<WorkerHealth>("health"),
      getAdminData<{ items: Scheduled[] }>("scheduled-announcements"),
      getAdminData<{ items: Poll[] }>("polls"),
      getAdminData<{ items: AdminAccount[] }>("admins"),
      getAdminData<{ items: AutomationRule[] }>("automation")
    ]);
    feedback = feedbackData?.items ?? [];
    analytics = analyticsData;
    health = healthData;
    scheduled = scheduleData?.items ?? [];
    polls = pollData?.items ?? [];
    admins = adminData?.items ?? [];
    automationRules = automationData?.items ?? [];
  } catch {
    // Operations widgets remain optional until migration 007 is applied.
  }

  try {
    market = await getAdminData<MarketSummary>("market/summary");
  } catch {
    market = null;
  }

  const canSupport = ["owner", "supervisor", "support_agent"].includes(currentAdmin?.role ?? "");
  const canManageChannels = ["owner", "supervisor"].includes(currentAdmin?.role ?? "");

  return (
    <main className="shell">
      <header className="topbar">
        <div><p className="eyebrow">REZA / CONTROL ROOM</p><h1>داشبورد مدیریت</h1><p className="muted">{session.user.email} · نقش: {currentAdmin?.role ?? "نامشخص"} · {currentAdmin?.staging_mode ? "محیط آزمایشی" : "محیط اصلی"}</p></div>
        <form action={async () => { "use server"; await signOut({ redirectTo: "/login" }); }}>
          <button className="secondary" type="submit">خروج</button>
        </form>
      </header>
      {apiError && <p className="notice">{apiError}</p>}
      <section><h2>نمای کلی</h2><div className="metrics">
        <Metric label="کل کاربران" value={overview?.users_total}/>
        <Metric label="رضایت پیام ناشناس" value={overview?.anonymous_opt_in}/>
        <Metric label="رضایت اطلاعیه‌ها" value={overview?.broadcast_opt_in}/>
        <Metric label="مسدودشده‌ها" value={overview?.blocked_users}/>
        <Metric label="گزارش‌های باز" value={overview?.open_reports}/>
        <Metric label="ارسال‌های در صف" value={overview?.queued_broadcasts}/>
        <Metric label="ارسال‌های در حال پردازش" value={overview?.processing_broadcasts}/>
        <Metric label="ارسال‌های ناموفق" value={overview?.failed_broadcasts}/>
      </div></section>
      <section className="panel"><h2>بازار ارز و رمزارز</h2>
        {market ? <><p>دلار آزاد: {market.usd_toman.toLocaleString("fa-IR")} تومان · تتر: {market.usdt_toman.toLocaleString("fa-IR")} تومان</p><p className="muted">زمان نرخ دلار: {new Date(market.usd_observed_at).toLocaleString("fa-IR")}</p>
          <div className="table-wrap"><table><thead><tr><th>دارایی</th><th>قیمت دلاری</th><th>قیمت تومانی</th><th>زمان داده</th></tr></thead><tbody>{market.assets.map(a => <tr key={a.symbol}><td>{a.symbol}</td><td>{a.price_usd.toLocaleString("en-US", { maximumFractionDigits: 4 })}</td><td>{a.price_toman.toLocaleString("fa-IR", { maximumFractionDigits: 0 })}</td><td>{new Date(a.observed_at).toLocaleString("fa-IR")}</td></tr>)}</tbody></table></div></> : <p className="muted">داده بازار در دسترس نیست یا قدیمی است.</p>}
      </section>
      <section className="panel"><h2>کانال‌های اطلاع‌رسانی</h2>
        <div className="table-wrap"><table><thead><tr><th>شناسه کانال</th><th>وضعیت</th><th>اقدام</th></tr></thead><tbody>{channels.map(c => <tr key={c.channel_id}><td>{c.channel_id}</td><td>{c.enabled ? "فعال" : "غیرفعال"}</td><td>{canManageChannels ? <form action={setChannelEnabled}><input type="hidden" name="channelId" value={c.channel_id}/><input type="hidden" name="enabled" value={c.enabled ? "false" : "true"}/><button className={c.enabled ? "small danger" : "small secondary"} type="submit">{c.enabled ? "غیرفعال‌سازی" : "فعال‌سازی"}</button></form> : "فقط مشاهده"}</td></tr>)}{!channels.length && <tr><td colSpan={3}>کانالی ثبت نشده است؛ مدیر می‌تواند از دستور /addchannel استفاده کند.</td></tr>}</tbody></table></div>
      </section>
      <section className="panel"><h2>مدیریت کاربران</h2>
        <div className="table-wrap"><table><thead><tr><th>شناسه کاربر</th><th>رضایت ناشناس</th><th>رضایت اطلاعیه</th><th>آخرین فعالیت</th><th>وضعیت</th><th>اقدام</th></tr></thead>
          <tbody>{users.map(u => <tr key={u.user_id}><td>{u.user_id}</td><td>{u.anonymous_enabled ? "فعال" : "غیرفعال"}</td><td>{u.broadcast_enabled ? "فعال" : "غیرفعال"}</td><td>{new Date(u.last_seen_at).toLocaleString("fa-IR")}</td><td>{u.blocked ? "مسدود" : "فعال"}</td><td>{canSupport ? <form action={setUserBlocked}><input type="hidden" name="userId" value={u.user_id}/><input type="hidden" name="blocked" value={u.blocked ? "false" : "true"}/><button className={u.blocked ? "small secondary" : "small danger"} type="submit">{u.blocked ? "رفع مسدودی" : "مسدودسازی"}</button></form> : "فقط مشاهده"}</td></tr>)}
          {!users.length && <tr><td colSpan={6}>کاربری برای نمایش وجود ندارد.</td></tr>}</tbody></table></div>
      </section>
      <section className="panel"><h2>درخواست‌های پشتیبانی</h2>
        <p className="muted">محتوای پیام‌ها ذخیره نمی‌شود؛ این بخش فقط وضعیت و فرادادهٔ مکالمه‌ها را نشان می‌دهد.</p>
        <form method="GET" className="actions">
          <input name="q" defaultValue={filters.q ?? ""} placeholder="جست‌وجو با شناسه تیکت یا شناسه کاربر"/>
          <select name="status" defaultValue={filters.status ?? ""}><option value="">همه وضعیت‌ها</option><option value="open">باز</option><option value="pending">در حال پیگیری</option><option value="resolved">حل‌شده</option><option value="closed">بسته</option></select>
          <select name="priority" defaultValue={filters.priority ?? ""}><option value="">همه اولویت‌ها</option><option value="low">کم</option><option value="normal">عادی</option><option value="high">زیاد</option><option value="urgent">فوری</option></select>
          <input name="category" defaultValue={filters.category ?? ""} maxLength={40} placeholder="دسته‌بندی"/>
          <button className="small secondary" type="submit">جست‌وجو و فیلتر</button>
          <Link href="/">پاک‌کردن فیلترها</Link>
        </form>
        <div className="table-wrap"><table><thead><tr><th>شناسه پیگیری</th><th>کاربر</th><th>تعداد پیام</th><th>وضعیت</th><th>اولویت</th><th>دسته</th><th>آخرین فعالیت</th><th>ذخیره</th></tr></thead>
          <tbody>{conversations.map(item => <tr key={item.public_ref}>
            <td>{item.public_ref}</td><td>{item.sender_user_id}</td><td>{item.message_count}</td>
            <td colSpan={5}>{canSupport ? <div className="actions">
              <form action={updateConversation} className="actions">
                <input type="hidden" name="publicRef" value={item.public_ref}/>
                <select name="status" defaultValue={item.status}><option value="open">باز</option><option value="pending">در حال پیگیری</option><option value="resolved">حل‌شده</option><option value="closed">بسته</option></select>
                <select name="priority" defaultValue={item.priority}><option value="low">کم</option><option value="normal">عادی</option><option value="high">زیاد</option><option value="urgent">فوری</option></select>
                <input name="category" defaultValue={item.category} maxLength={40} aria-label="دسته‌بندی"/>
                <button className="small secondary" type="submit">ذخیره</button>
              </form>
              {canManageChannels && <form action={assignConversation} className="actions">
                <input type="hidden" name="publicRef" value={item.public_ref}/>
                <select name="adminId" defaultValue={item.assigned_admin_id ?? ""} required>
                  <option value="" disabled>تخصیص به مدیر</option>
                  {admins.filter(a => a.active && ["owner", "supervisor", "support_agent"].includes(a.role)).map(a => <option key={a.telegram_user_id} value={a.telegram_user_id}>{a.role} · {a.telegram_user_id}</option>)}
                </select>
                <button className="small secondary" type="submit">تخصیص</button>
              </form>}
              <span>{new Date(item.last_message_at).toLocaleString("fa-IR")}</span>
            </div> : "فقط مشاهده"}</td>
          </tr>)}
          {!conversations.length && <tr><td colSpan={8}>هنوز مکالمه‌ای ثبت نشده یا migration 006 در محیط اجرا اعمال نشده است.</td></tr>}</tbody></table></div>
      </section>
      <section className="panel"><h2>آمار پیشرفته</h2>
        <p>در بازه {analytics?.days ?? 30} روز گذشته</p>
        <div className="metrics">
          <Metric label="کل مکالمه‌ها" value={analytics?.totals.conversations}/>
          <Metric label="بازخوردها" value={analytics?.totals.feedback}/>
          <Metric label="اطلاعیه‌های زمان‌بندی‌شده" value={analytics?.totals.scheduled}/>
          <Metric label="مکالمه‌های فعال" value={analytics?.totals.active_conversations}/>
        </div>
        <div className="table-wrap"><table><thead><tr><th>روز</th><th>مکالمه‌های جدید</th></tr></thead><tbody>
          {(analytics?.daily ?? []).map(day => <tr key={day.date}><td>{day.date}</td><td>{day.conversations}</td></tr>)}
          {!analytics?.daily.length && <tr><td colSpan={2}>داده‌ای برای نمایش نیست.</td></tr>}
        </tbody></table></div>
        <p><a href="/api/admin/conversations.csv">دریافت خروجی CSV مکالمه‌ها</a></p>
      </section>
      <section className="panel"><h2>سلامت سرویس‌ها</h2>
        <div className="table-wrap"><table><thead><tr><th>Worker</th><th>آخرین heartbeat</th><th>وضعیت</th></tr></thead><tbody>
          {(health?.workers ?? []).map(worker => <tr key={worker.name}><td>{worker.name}</td><td>{new Date(worker.last_seen_at).toLocaleString("fa-IR")}</td><td>{worker.healthy ? "سالم" : "نیازمند بررسی"}</td></tr>)}
          {!health?.workers.length && <tr><td colSpan={3}>هنوز heartbeat ثبت نشده است.</td></tr>}
        </tbody></table></div>
        <p className="muted">صف اعلان‌ها: {health?.queues.queued_notifications ?? "—"} · صف اطلاعیه‌ها: {health?.queues.queued_broadcasts ?? "—"} · ناموفق: {health?.queues.failed_broadcasts ?? "—"}</p>
      </section>
      <section className="panel"><h2>اطلاعیه‌های زمان‌بندی‌شده</h2>
        <div className="table-wrap"><table><thead><tr><th>شناسه</th><th>زمان UTC</th><th>وضعیت</th></tr></thead><tbody>
          {scheduled.map(item => <tr key={item.id}><td>{item.id}</td><td>{new Date(item.scheduled_at).toLocaleString("fa-IR")}</td><td>{item.status}</td></tr>)}
          {!scheduled.length && <tr><td colSpan={3}>زمان‌بندی‌ای برای نمایش وجود ندارد.</td></tr>}
        </tbody></table></div>
      </section>
      <section className="panel"><h2>بازخورد کاربران</h2>
        <div className="table-wrap"><table><thead><tr><th>کاربر</th><th>امتیاز</th><th>نظر</th><th>زمان</th></tr></thead><tbody>
          {feedback.map(item => <tr key={item.id}><td>{item.user_id}</td><td>{item.rating}/5</td><td>{item.comment ?? "—"}</td><td>{new Date(item.created_at).toLocaleString("fa-IR")}</td></tr>)}
          {!feedback.length && <tr><td colSpan={4}>بازخوردی ثبت نشده است.</td></tr>}
        </tbody></table></div>
      </section>
      <section className="panel"><h2>نظرسنجی‌ها</h2>
        <div className="table-wrap"><table><thead><tr><th>شناسه</th><th>سوال</th><th>وضعیت</th><th>تحویل موفق</th><th>ناموفق</th></tr></thead><tbody>
          {polls.map(poll => <tr key={poll.id}><td>{poll.id}</td><td>{poll.question}</td><td>{poll.status}</td><td>{poll.delivered}/{poll.recipients}</td><td>{poll.failed}</td></tr>)}
          {!polls.length && <tr><td colSpan={5}>نظرسنجی‌ای ثبت نشده است.</td></tr>}
        </tbody></table></div>
      </section>
      <section className="panel"><h2>قوانین اتوماسیون</h2>
        <p className="muted">قوانین فقط بر اساس نوع پیام و فرادادهٔ تیکت اجرا می‌شوند؛ متن و رسانه پیام برای ساخت قانون تحلیل یا ذخیره نمی‌شود.</p>
        <div className="table-wrap"><table><thead><tr><th>شناسه</th><th>محرک</th><th>نوع پیام</th><th>عملیات</th><th>وضعیت</th></tr></thead><tbody>
          {automationRules.map(rule => <tr key={rule.id}><td>{rule.id}</td><td>{rule.trigger_type}</td><td>{rule.message_type ?? "همه"}</td><td>{rule.action_type}: {rule.action_value}</td><td>{rule.enabled ? "فعال" : "غیرفعال"}</td></tr>)}
          {!automationRules.length && <tr><td colSpan={5}>قانونی ثبت نشده است؛ مدیر می‌تواند از /automation استفاده کند.</td></tr>}
        </tbody></table></div>
      </section>
      <section className="panel"><h2>مدیران و سطح دسترسی</h2>
        <p className="muted">مدیران تلگرام با نقش‌های محدودشده؛ حساب داشبورد فقط با ایمیل تأییدشده و ثبت‌شده قابل ورود است.</p>
        <div className="table-wrap"><table><thead><tr><th>شناسه تلگرام</th><th>ایمیل داشبورد</th><th>نقش</th><th>وضعیت</th></tr></thead><tbody>
          {admins.map(admin => <tr key={admin.telegram_user_id}><td>{admin.telegram_user_id}</td><td>{admin.email ?? "ثبت نشده"}</td><td>{admin.role}</td><td>{admin.active ? "فعال" : "غیرفعال"}</td></tr>)}
          {!admins.length && <tr><td colSpan={4}>مدیری ثبت نشده است.</td></tr>}
        </tbody></table></div>
      </section>
      <section className="panel"><h2>گزارش‌های اخیر</h2>
        <div className="table-wrap"><table><thead><tr><th>شناسه</th><th>گزارش‌دهنده</th><th>پیام مرجع</th><th>وضعیت</th><th>زمان</th><th>اقدام</th></tr></thead>
          <tbody>{reports.map(r => <tr key={r.id}><td>{r.id}</td><td>{r.reporter_user_id}</td><td>{r.route_message_id}</td><td>{r.status}</td><td>{new Date(r.created_at).toLocaleString("fa-IR")}</td><td>{r.status === "open" && canSupport ? <div className="actions"><form action={updateReportStatus}><input type="hidden" name="reportId" value={r.id}/><input type="hidden" name="status" value="reviewed"/><button className="small secondary" type="submit">بررسی شد</button></form><form action={updateReportStatus}><input type="hidden" name="reportId" value={r.id}/><input type="hidden" name="status" value="dismissed"/><button className="small danger" type="submit">رد گزارش</button></form><form action={blockReportedSender}><input type="hidden" name="reportId" value={r.id}/><button className="small danger" type="submit">مسدودسازی فرستنده</button></form></div> : "—"}</td></tr>)}
          {!reports.length && <tr><td colSpan={6}>گزارشی برای نمایش وجود ندارد.</td></tr>}</tbody></table></div>
      </section>
      <section className="panel"><h2>رویدادهای مدیریتی</h2>
        <div className="table-wrap"><table><thead><tr><th>شناسه</th><th>مدیر</th><th>رویداد</th><th>زمان</th></tr></thead>
          <tbody>{audit.map(a => <tr key={a.id}><td>{a.id}</td><td>{a.actor_user_id ?? "سیستم"}</td><td>{a.event_type}</td><td>{new Date(a.created_at).toLocaleString("fa-IR")}</td></tr>)}
          {!audit.length && <tr><td colSpan={4}>رویدادی برای نمایش وجود ندارد.</td></tr>}</tbody></table></div>
      </section>
      <footer>مدیریت گزارش‌ها و کاربران؛ محتوای پیام‌ها نمایش یا ذخیره نمی‌شود.</footer>
    </main>
  );
}
