import { signIn } from "../../../auth";

export default function LoginPage() {
  return (
    <main className="shell">
      <section className="panel login">
        <p className="eyebrow">REZA / CONTROL ROOM</p>
        <h1>ورود مدیر</h1>
        <p className="muted">ورود فقط برای حساب مدیرِ تأییدشده فعال است.</p>
        <form action={async () => {
          "use server";
          await signIn("google", { redirectTo: "/" });
        }}>
          <button className="primary" type="submit">ورود امن با حساب گوگل</button>
        </form>
      </section>
    </main>
  );
}