import { redirect } from "next/navigation";
import { auth, signOut } from "../../auth";
import { getAdminData } from "../server/admin-api";
import { blockReportedSender, setChannelEnabled, setUserBlocked, updateReportStatus } from "../server/actions";

type Overview = Record<string, number>;
type Report = { id: number; reporter_user_id: number; route_message_id: number; status: string; created_at: string };
type Audit = { id: number; actor_user_id: number | null; event_type: string; created_at: string };
type AdminUser = { user_id: number; created_at: string; last_seen_at: string; blocked: boolean; anonymous_enabled: boolean; broadcast_enabled: boolean };
type Channel = { channel_id: number; enabled: boolean; created_at: string };
type Group = { chat_id: number; title: string; message_count: number; daily_report: boolean; ai_replies: number; warnings: number; updated_at: string };
type MarketSummary = { usd_toman: number; usdt_toman: number; usd_observed_at: string; assets: { symbol: string; price_usd: number; price_toman: number; price_usdt: number; observed_at: string }[] };

function Metric({ label, value }: { label: string; value?: number }) {
  return <article className="metric"><span>{label}</span><strong>{value ?? "—"}</strong></article>;
}

export default async function Home() {
  const session = await auth();
  if (!session?.user?.email) redirect("/login");

  let overview: Overview | null = null;
  let reports: Report[] = [];
  let users: AdminUser[] = [];
  let channels: Channel[] = [];
  let groups: Group[] = [];
  let market: MarketSummary | null = null;
  let audit: Audit[] = [];
  let apiError = "";
  try {
    const [overviewData, reportData, auditData, userData, channelData] = await Promise.all([
      getAdminData<Overview>("overview"),
      getAdminData<{ items: Report[] }>("moderation/reports"),
      getAdminData<{ items: Audit[] }>("audit"),
      getAdminData<{ items: AdminUser[] }>("users"),
      getAdminData<{ items: Channel[] }>("channels"),
      getAdminData<{ items: Group[] }>("groups")
    ]);
    overview = overviewData;
    reports = reportData?.items ?? [];
    audit = auditData?.items ?? [];
    users = userData?.items ?? [];
    channels = channelData?.items ?? [];
    groups = (await getAdminData<{ items: Group[] }>("groups"))?.items ?? [];
  } catch {
    apiError = "اتصال به API برقرار نشد؛ تنظیمات سرور یا وضعیت API را بررسی کنید.";
  }
  try {
    market = await getAdminData<MarketSummary>("market/summary");
  } catch {
    market = null;
  }

  return (
    <main className="shell">
      <header className="topbar">
        <div><p className="eyebrow">REZA / CONTROL ROOM</p><h1>داشبورد مدیریت</h1><p className="muted">{session.user.email}</p></div>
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
      <section className="panel"><h2>مدیریت گروه‌ها</h2>
        <p className="muted">آمار تجمیعی گروه‌ها؛ متن پیام‌های گروه در این داشبورد ذخیره یا نمایش داده نمی‌شود.</p>
        <div className="table-wrap"><table><thead><tr><th>گروه</th><th>شناسه</th><th>تعداد پیام</th><th>پاسخ AI</th><th>اخطارها</th><th>گزارش روزانه</th></tr></thead><tbody>
          {groups.map(g => <tr key={g.chat_id}><td>{g.title || "گروه بدون عنوان"}</td><td>{g.chat_id}</td><td>{g.message_count}</td><td>{g.ai_replies}</td><td>{g.warnings}</td><td>{g.daily_report ? "فعال" : "غیرفعال"}</td></tr>)}
          {!groups.length && <tr><td colSpan={6}>هنوز گروهی ثبت نشده است؛ ربات را به گروه اضافه و /group_setup را اجرا کنید.</td></tr>}
        </tbody></table></div>
      </section>
      <section className="panel"><h2>کانال‌های اطلاع‌رسانی</h2>
        <div className="table-wrap"><table><thead><tr><th>شناسه کانال</th><th>وضعیت</th><th>اقدام</th></tr></thead><tbody>{channels.map(c => <tr key={c.channel_id}><td>{c.channel_id}</td><td>{c.enabled ? "فعال" : "غیرفعال"}</td><td><form action={setChannelEnabled}><input type="hidden" name="channelId" value={c.channel_id}/><input type="hidden" name="enabled" value={c.enabled ? "false" : "true"}/><button className={c.enabled ? "small danger" : "small secondary"} type="submit">{c.enabled ? "غیرفعال‌سازی" : "فعال‌سازی"}</button></form></td></tr>)}{!channels.length && <tr><td colSpan={3}>کانالی ثبت نشده است؛ مدیر می‌تواند از دستور /addchannel استفاده کند.</td></tr>}</tbody></table></div>
      </section>
      <section className="panel"><h2>مدیریت کاربران</h2>
        <div className="table-wrap"><table><thead><tr><th>شناسه کاربر</th><th>رضایت ناشناس</th><th>رضایت اطلاعیه</th><th>آخرین فعالیت</th><th>وضعیت</th><th>اقدام</th></tr></thead>
          <tbody>{users.map(u => <tr key={u.user_id}><td>{u.user_id}</td><td>{u.anonymous_enabled ? "فعال" : "غیرفعال"}</td><td>{u.broadcast_enabled ? "فعال" : "غیرفعال"}</td><td>{new Date(u.last_seen_at).toLocaleString("fa-IR")}</td><td>{u.blocked ? "مسدود" : "فعال"}</td><td><form action={setUserBlocked}><input type="hidden" name="userId" value={u.user_id}/><input type="hidden" name="blocked" value={u.blocked ? "false" : "true"}/><button className={u.blocked ? "small secondary" : "small danger"} type="submit">{u.blocked ? "رفع مسدودی" : "مسدودسازی"}</button></form></td></tr>)}
          {!users.length && <tr><td colSpan={6}>کاربری برای نمایش وجود ندارد.</td></tr>}</tbody></table></div>
      </section>
      <section className="panel"><h2>گزارش‌های اخیر</h2>
        <div className="table-wrap"><table><thead><tr><th>شناسه</th><th>گزارش‌دهنده</th><th>پیام مرجع</th><th>وضعیت</th><th>زمان</th><th>اقدام</th></tr></thead>
          <tbody>{reports.map(r => <tr key={r.id}><td>{r.id}</td><td>{r.reporter_user_id}</td><td>{r.route_message_id}</td><td>{r.status}</td><td>{new Date(r.created_at).toLocaleString("fa-IR")}</td><td>{r.status === "open" ? <div className="actions"><form action={updateReportStatus}><input type="hidden" name="reportId" value={r.id}/><input type="hidden" name="status" value="reviewed"/><button className="small secondary" type="submit">بررسی شد</button></form><form action={updateReportStatus}><input type="hidden" name="reportId" value={r.id}/><input type="hidden" name="status" value="dismissed"/><button className="small danger" type="submit">رد گزارش</button></form><form action={blockReportedSender}><input type="hidden" name="reportId" value={r.id}/><button className="small danger" type="submit">مسدودسازی فرستنده</button></form></div> : "—"}</td></tr>)}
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
