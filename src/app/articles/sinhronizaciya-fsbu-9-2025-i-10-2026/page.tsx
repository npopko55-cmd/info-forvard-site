import type { Metadata } from "next";
import { ArticlePage } from "@/components/article/article-page";
import { getArticle } from "@/lib/articles";

const article = getArticle("sinhronizaciya-fsbu-9-2025-i-10-2026");

export const metadata: Metadata = {
  title: article.meta.title,
  description: article.meta.description,
};

export default function Page() {
  return <ArticlePage article={article} />;
}
