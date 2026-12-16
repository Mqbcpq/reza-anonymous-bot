import NextAuth from "next-auth";
import Google from "next-auth/providers/google";

const adminEmails = new Set((process.env.ADMIN_EMAILS ?? process.env.ADMIN_EMAIL ?? "").split(",").map(value => value.trim().toLowerCase()).filter(Boolean));

export const { handlers, auth, signIn, signOut } = NextAuth({
  trustHost: true,
  secret: process.env.AUTH_SECRET,
  session: { strategy: "jwt", maxAge: 60 * 60 * 4 },
  providers: [Google],
  pages: { signIn: "/login" },
  callbacks: {
    async signIn({ profile }) {
      const email = typeof profile?.email === "string" ? profile.email.toLowerCase() : "";
      return Boolean(email && adminEmails.has(email) && profile?.email_verified === true);
    },
    async session({ session }) {
      return session;
    }
  }
});